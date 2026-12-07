"""대규모 채용시장 파이프라인 공용 스키마 계약, 정규화, 경로 안전 및 원자적 저장 모듈."""
from __future__ import annotations

from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2

SCHEMA_VERSION = 1

COMPANY_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

VALID_MODALITIES = frozenset(
    {"hard_required", "core_stack_group", "soft_required", "preferred", "user_exclusion"}
)
VALID_DIRECTIONS = frozenset({"posting_to_candidate", "candidate_to_posting"})
VALID_LEAF_OPERATORS = frozenset({"presence", "numeric_range", "ordered_scale", "set_match"})
VALID_COMPOSITE_OPERATORS = frozenset({"any_of", "all_of"})
VALID_SET_MODES = frozenset({"any_in", "all_in", "none_in"})
VALID_CERTAINTIES = frozenset({"explicit", "ambiguous"})
VALID_VALIDITIES = frozenset({"permanent", "expiring"})

VALID_AXES = ("axis1_official", "axis2_metrics", "axis3_reviews")
VALID_AXES_SET = frozenset(VALID_AXES)
VALID_SNAPSHOT_STATUSES = frozenset({"collected", "no_public_data", "blocked"})
ALLOWED_IDENTIFIERS = frozenset({"domain", "biz_reg_no", "ceo", "location", "legal_name"})
VALID_RED_FLAG_CATEGORIES = frozenset({"danger_signal", "axis2_contradiction"})

VALID_LENSES = ("business", "tech", "culture")
VALID_LENSES_SET = frozenset(VALID_LENSES)
VALID_SIGNALS = frozenset({"red_flag", "caution", "clear", "insufficient_data"})
SIGNAL_PRIORITY: dict[str, int] = {
    "clear": 0,
    "insufficient_data": 1,
    "caution": 2,
    "red_flag": 3,
}
VALID_DISQUALIFY_CATEGORIES = frozenset(
    {
        "posting_disqualifier",
        "core_stack_zero_match",
        "user_exclusion",
        "danger_signal",
        "axis2_contradiction",
    }
)
VALID_EVIDENCE_AXES = frozenset(
    {"posting", "axis1_official", "axis2_metrics", "axis3_reviews", "user_wishes"}
)

FORBIDDEN_SCORE_KEYS = frozenset(
    {
        "score",
        "total_score",
        "fit_score",
        "match_score",
        "rating",
        "stars",
        "percent",
        "percentage",
        "rank",
        "ranking",
        "priority_score",
        "weight",
        "weighted_score",
        "점수",
        "적합도",
        "순위",
        "별점",
        "평점",
    }
)

_PRESET_DIR = Path(__file__).resolve().parent

_CORP_PATTERNS = [
    re.compile(r"\(\s*주\s*\)"),
    re.compile(r"\(\s*유\s*\)"),
    re.compile(r"㈜"),
    re.compile(r"주식회사"),
    re.compile(r"유한회사"),
    re.compile(r"\bco\.?\s*,?\s*ltd\.?(?=\s|$)", re.IGNORECASE),
    re.compile(r"\binc\.?(?=\s|$)", re.IGNORECASE),
    re.compile(r"\bcorp\.?(?=\s|$)", re.IGNORECASE),
    re.compile(r"\bltd\.?(?=\s|$)", re.IGNORECASE),
    re.compile(r"\bllc\.?(?=\s|$)", re.IGNORECASE),
]


class MarketError(Exception):
    """데이터 손상·스키마 위반·실행 오류 (종료 코드 1)."""


class PathBoundaryError(Exception):
    """인자·경로 경계·심볼릭 링크 위반 (종료 코드 2)."""


def today_iso() -> str:
    return date.today().isoformat()


def parse_iso_date(raw: str, field_name: str = "date") -> date:
    if not isinstance(raw, str) or not DATE_RE.match(raw):
        raise MarketError(f"{field_name}는 YYYY-MM-DD 형식이어야 합니다: {raw!r}")
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise MarketError(f"유효하지 않은 날짜({field_name}): {raw!r}") from exc


def _check_no_parent_escape(raw_path: Path) -> None:
    if ".." in raw_path.parts:
        raise PathBoundaryError(f"상위 경로 탈출('..')은 허용되지 않습니다: {raw_path}")


def _check_no_symlink_chain(base_resolved: Path, target_unres: Path) -> None:
    """base_resolved 아래 target_unres까지의 모든 구성 요소 중 심볼릭 링크를 차단한다."""
    if base_resolved.is_symlink():
        raise PathBoundaryError(f"기준 루트가 심볼릭 링크입니다: {base_resolved}")
    # target_unres가 base_resolved 기준 상대/절대 어떤 형태든 각 경로 단계 검사
    cur = target_unres
    chain: list[Path] = []
    while True:
        chain.append(cur)
        if cur.parent == cur:
            break
        try:
            if cur.resolve() == base_resolved:
                break
        except OSError:
            pass
        cur = cur.parent
    for node in reversed(chain):
        if os.path.islink(node):
            raise PathBoundaryError(f"심볼릭 링크 경로는 허용되지 않습니다: {node}")


def ensure_safe_subpath(
    base_root: Path,
    target: str | Path,
    *,
    require_ext: str | None = None,
) -> Path:
    """대상 경로가 base_root 하위에 있고 '..' 및 심볼릭 링크가 없음을 검증한다."""
    raw = Path(target)
    _check_no_parent_escape(raw)
    if base_root.is_symlink():
        raise PathBoundaryError(f"기준 루트가 심볼릭 링크입니다: {base_root}")
    base_resolved = base_root.resolve()
    candidate = raw if raw.is_absolute() else (base_resolved / raw)
    _check_no_symlink_chain(base_resolved, candidate)
    resolved = candidate.resolve()
    try:
        resolved.relative_to(base_resolved)
    except ValueError as exc:
        raise PathBoundaryError(
            f"허용된 경로 경계({base_resolved}) 밖의 경로입니다: {target}"
        ) from exc
    if require_ext is not None and resolved.suffix.lower() != require_ext.lower():
        raise PathBoundaryError(
            f"확장자 '{require_ext}'만 허용됩니다: {target}"
        )
    return resolved


def resolve_project_subpath(
    project_root: Path,
    allowed_rel_root: str,
    target: str | Path,
    *,
    require_ext: str | None = None,
) -> Path:
    """project_root 기준으로 상대 경로를 해석하고 allowed_rel_root 경계를 강제한다."""
    raw = Path(target)
    _check_no_parent_escape(raw)
    if project_root.is_symlink():
        raise PathBoundaryError(f"프로젝트 루트가 심볼릭 링크입니다: {project_root}")
    proj_res = project_root.resolve()
    allowed_base = proj_res / allowed_rel_root
    _check_no_symlink_chain(proj_res, allowed_base)
    candidate = raw if raw.is_absolute() else (proj_res / raw)
    return ensure_safe_subpath(allowed_base, candidate, require_ext=require_ext)


def ensure_safe_input_file(target: str | Path) -> Path:
    """저장소 밖 OS 임시 파일을 포함한 일반 읽기 전용 파일을 검증한다(심볼릭 링크·디렉터리 거부)."""
    p = Path(target)
    if os.path.islink(p):
        raise PathBoundaryError(f"입력 파일에 심볼릭 링크는 허용되지 않습니다: {target}")
    if not p.exists():
        raise PathBoundaryError(f"입력 파일이 존재하지 않습니다: {target}")
    if not p.is_file():
        raise PathBoundaryError(f"입력 경로가 일반 파일이 아닙니다: {target}")
    return p.resolve()


def atomic_write_text(path: Path, text: str) -> None:
    """UTF-8 LF로 임시 파일에 기록한 뒤 os.replace로 원자적 교체한다."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", suffix=".part", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(normalized)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def atomic_write_json(path: Path, data: Any) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    atomic_write_text(path, text)


def load_json_checked(
    path: Path,
    *,
    expected_version: int | None = SCHEMA_VERSION,
    label: str | None = None,
) -> dict[str, Any]:
    """UTF-8 JSON 객체를 읽고 schema_version == expected_version을 Fail-Closed 검증한다."""
    desc = label or str(path)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MarketError(f"{desc} 파일을 읽을 수 없습니다: {exc}") from exc
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MarketError(f"{desc} JSON 구문이 손상되었습니다: {exc}") from exc
    if not isinstance(obj, dict):
        raise MarketError(f"{desc} 최상위 JSON은 객체(dict)여야 합니다.")
    if expected_version is not None:
        ver = obj.get("schema_version")
        if isinstance(ver, bool) or ver != expected_version:
            raise MarketError(
                f"{desc} 지원되지 않는 schema_version입니다(기대 {expected_version}, 실제 {ver!r})."
            )
    return obj


def normalize_company_name(name: str) -> str:
    """법인 접두·접미사 제거, 소문자화, 연속 공백 축소로 결정론적 정규화 이름을 반환한다."""
    text = str(name or "").strip()
    for pat in _CORP_PATTERNS:
        text = pat.sub(" ", text)
    text = re.sub(r"[\s,·]+", " ", text).strip().lower()
    return text


def generate_company_id(canonical_name: str) -> str:
    """정규화 회사명에서 ASCII 슬러그를 만들고, 비-ASCII 전용 이름은 co-{sha256[:10]} 폴백한다."""
    norm = normalize_company_name(canonical_name)
    if not norm:
        raise MarketError("빈 회사명에서는 company_id를 생성할 수 없습니다.")
    ascii_only = re.sub(r"[^a-z0-9_-]+", "-", norm)
    ascii_only = re.sub(r"-+", "-", ascii_only).strip("_-")[:64]
    if ascii_only and COMPANY_ID_RE.match(ascii_only):
        return ascii_only
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:10]
    return f"co-{digest}"


def validate_company_id(company_id: str) -> str:
    if not isinstance(company_id, str) or not COMPANY_ID_RE.match(company_id):
        raise MarketError(f"유효하지 않은 company_id 형식입니다: {company_id!r}")
    return company_id


def normalize_title(title: str) -> str:
    return re.sub(r"\s+", " ", str(title or "").strip()).lower()


def make_dedupe_key(company_id: str, title: str) -> str:
    return f"{company_id}|{normalize_title(title)}"


def generate_posting_id(dedupe_key: str, collected_at: str) -> str:
    digest = hashlib.sha256(f"{dedupe_key}|{collected_at}".encode("utf-8")).hexdigest()[:10]
    return f"post-{digest}"


def normalize_fact_key(key: str, key_aliases: dict[str, str] | None = None) -> str:
    norm = re.sub(r"\s+", " ", str(key or "").strip()).lower()
    if key_aliases:
        norm = key_aliases.get(norm, norm)
    return norm


def normalize_match_value(val: str, value_aliases: dict[str, str] | None = None) -> str:
    text = str(val or "").strip().lower()
    text = text.replace("c++", "cpp").replace("c#", "csharp")
    text = re.sub(r"\.js$", "", text)
    text = re.sub(r"[\s._-]+", "", text)
    if value_aliases:
        text = value_aliases.get(text, text)
    return text


def load_scales_preset(
    custom_scales: dict[str, list[str]] | None = None,
    preset_path: Path | None = None,
) -> dict[str, list[str]]:
    path = preset_path or (_PRESET_DIR / "scales_preset.json")
    data = load_json_checked(path, expected_version=SCHEMA_VERSION, label="scales_preset.json")
    raw_scales = data.get("scales")
    if not isinstance(raw_scales, dict):
        raise MarketError("scales_preset.json에 'scales' 객체가 필요합니다.")
    merged: dict[str, list[str]] = {}
    for sid, levels in raw_scales.items():
        if not isinstance(sid, str) or not isinstance(levels, list) or not all(isinstance(x, str) for x in levels):
            raise MarketError(f"scales_preset.json 서열표 형식이 잘못되었습니다: {sid!r}")
        merged[sid] = list(levels)
    if custom_scales is not None:
        if not isinstance(custom_scales, dict):
            raise MarketError("custom_scales는 객체(dict)여야 합니다.")
        for sid, levels in custom_scales.items():
            if not isinstance(sid, str) or not isinstance(levels, list) or not levels or not all(isinstance(x, str) for x in levels):
                raise MarketError(f"custom_scales 서열표 형식이 잘못되었습니다: {sid!r}")
            merged[sid] = list(levels)
    return merged


def load_key_aliases_preset(
    custom_aliases: dict[str, str] | None = None,
    custom_value_aliases: dict[str, str] | None = None,
    preset_path: Path | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    path = preset_path or (_PRESET_DIR / "key_aliases.json")
    data = load_json_checked(path, expected_version=SCHEMA_VERSION, label="key_aliases.json")
    raw_ka = data.get("key_aliases")
    raw_va = data.get("value_aliases")
    if not isinstance(raw_ka, dict) or not isinstance(raw_va, dict):
        raise MarketError("key_aliases.json에 'key_aliases' 및 'value_aliases' 객체가 필요합니다.")
    ka: dict[str, str] = {}
    for k, v in raw_ka.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise MarketError(f"key_aliases 항목 형식이 잘못되었습니다: {k!r}")
        ka[re.sub(r"\s+", " ", k.strip()).lower()] = re.sub(r"\s+", " ", v.strip()).lower()
    va: dict[str, str] = {}
    for k, v in raw_va.items():
        if not isinstance(k, str) or not isinstance(v, str):
            raise MarketError(f"value_aliases 항목 형식이 잘못되었습니다: {k!r}")
        va[normalize_match_value(k)] = normalize_match_value(v)

    if custom_aliases is not None:
        if not isinstance(custom_aliases, dict):
            raise MarketError("custom_aliases는 객체(dict)여야 합니다.")
        for k, v in custom_aliases.items():
            if not isinstance(k, str) or not isinstance(v, str):
                raise MarketError(f"custom_aliases 항목 형식이 잘못되었습니다: {k!r}")
            ka[re.sub(r"\s+", " ", k.strip()).lower()] = re.sub(r"\s+", " ", v.strip()).lower()
    if custom_value_aliases is not None:
        if not isinstance(custom_value_aliases, dict):
            raise MarketError("custom_value_aliases는 객체(dict)여야 합니다.")
        for k, v in custom_value_aliases.items():
            if not isinstance(k, str) or not isinstance(v, str):
                raise MarketError(f"custom_value_aliases 항목 형식이 잘못되었습니다: {k!r}")
            va[normalize_match_value(k)] = normalize_match_value(v)
    return ka, va


def compute_me_digest(me_dir: Path) -> dict[str, Any]:
    """me_dir 아래 숨김 제외 모든 .md 파일을 POSIX 상대 경로 순으로 정렬해 단일 SHA-256을 계산한다."""
    if not me_dir.exists() or not me_dir.is_dir():
        return {"me_digest": hashlib.sha256(b"").hexdigest(), "file_count": 0, "files": []}
    md_files: list[tuple[str, Path]] = []
    for root, dirs, files in os.walk(me_dir):
        root_p = Path(root)
        kept_dirs: list[str] = []
        for d in sorted(dirs):
            if d.startswith("."):
                continue
            dpath = root_p / d
            if os.path.islink(dpath):
                raise PathBoundaryError(f"me_dir 내부 심볼릭 링크 디렉터리는 허용되지 않습니다: {dpath}")
            kept_dirs.append(d)
        dirs[:] = kept_dirs
        for fname in sorted(files):
            if fname.startswith(".") or not fname.lower().endswith(".md"):
                continue
            full = root_p / fname
            if os.path.islink(full):
                raise PathBoundaryError(f"me_dir 내부 심볼릭 링크는 허용되지 않습니다: {full}")
            rel = full.relative_to(me_dir).as_posix()
            md_files.append((rel, full))
    md_files.sort(key=lambda x: x[0])
    h = hashlib.sha256()
    for rel, full in md_files:
        text = full.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
        h.update(f"{rel}\0{text}\0".encode("utf-8"))
    return {
        "me_digest": h.hexdigest(),
        "file_count": len(md_files),
        "files": [rel for rel, _ in md_files],
    }


def check_forbidden_score_keys(obj: Any, path_prefix: str = "") -> list[str]:
    """중첩 dict/list 어디에든 금지된 점수·서열 키가 있으면 경로 목록을 반환한다."""
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).strip().lower()
            here = f"{path_prefix}.{k}" if path_prefix else str(k)
            if kl in FORBIDDEN_SCORE_KEYS:
                found.append(here)
            found.extend(check_forbidden_score_keys(v, here))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            found.extend(check_forbidden_score_keys(item, f"{path_prefix}[{idx}]"))
    return found


def validate_condition_node(node: Any, path_prefix: str = "condition") -> dict[str, Any]:
    """5축 직교 조건 노드를 재귀 검증한다."""
    if not isinstance(node, dict):
        raise MarketError(f"{path_prefix}는 객체여야 합니다.")
    direction = node.get("direction")
    modality = node.get("modality")
    operator = node.get("operator")
    certainty = node.get("certainty", "explicit")

    if direction not in VALID_DIRECTIONS:
        raise MarketError(f"{path_prefix}.direction 오류: {direction!r}")
    if modality not in VALID_MODALITIES:
        raise MarketError(f"{path_prefix}.modality 오류: {modality!r}")
    if certainty not in VALID_CERTAINTIES:
        raise MarketError(f"{path_prefix}.certainty 오류: {certainty!r}")

    if operator in VALID_COMPOSITE_OPERATORS:
        if modality == "core_stack_group":
            raise MarketError(f"{path_prefix}: core_stack_group은 set_match(any_in) 단말 노드여야 합니다.")
        children = node.get("children")
        if not isinstance(children, list) or not children:
            raise MarketError(f"{path_prefix}.children는 비어 있지 않은 리스트여야 합니다.")
        for idx, child in enumerate(children):
            validate_condition_node(child, f"{path_prefix}.children[{idx}]")
        return node

    if operator not in VALID_LEAF_OPERATORS:
        raise MarketError(f"{path_prefix}.operator 오류: {operator!r}")
    key = node.get("key")
    if not isinstance(key, str) or not key.strip():
        raise MarketError(f"{path_prefix}.key가 필요합니다.")
    params = node.get("params", {})
    if not isinstance(params, dict):
        raise MarketError(f"{path_prefix}.params는 객체여야 합니다.")
    if operator == "set_match":
        mode = params.get("mode")
        if mode not in VALID_SET_MODES:
            raise MarketError(f"{path_prefix}.params.mode 오류: {mode!r}")
        values = params.get("values")
        if not isinstance(values, list):
            raise MarketError(f"{path_prefix}.params.values는 리스트여야 합니다.")
    if modality == "core_stack_group":
        if operator != "set_match" or params.get("mode") != "any_in":
            raise MarketError(
                f"{path_prefix}: core_stack_group은 operator='set_match' 및 mode='any_in'만 허용합니다."
            )
    if operator == "ordered_scale":
        if not isinstance(params.get("scale_id"), str) or not params["scale_id"].strip():
            raise MarketError(f"{path_prefix}.params.scale_id가 필요합니다.")
    return node
