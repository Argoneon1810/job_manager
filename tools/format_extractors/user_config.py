"""기기 로컬 사용자 정의 포맷 어댑터 설정(extractors.json) 로더 및 검증기."""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from pathlib import Path
from typing import Any

from .contracts import CLI_TIMEOUT_SECONDS, is_inside_repo

CONFIG_ENV_VAR = "JOB_MANAGER_EXTRACTORS_CONFIG"
SUPPORTED_CONFIG_VERSION = 1

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
_EXT_RE = re.compile(r"^\.[a-z0-9]{1,12}$")
_ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
_ALLOWED_MODES = frozenset({"auto", "text", "visual", "both"})
_DEFAULT_MODES: tuple[str, ...] = ("auto", "text", "visual", "both")
_ALLOWED_PRIORITIES = frozenset({"prepend", "append", "replace"})
_ALLOWED_OUTPUT_KINDS = frozenset({"text", "pdf", "json", "image", "html", "manifest"})
_ALLOWED_PLACEHOLDERS = frozenset({"{input}", "{out_dir}", "{mode}", "{stem}"})
_PLACEHOLDER_TOKEN_RE = re.compile(r"\{(input|out_dir|mode|stem)\}")
_MIN_TIMEOUT = 1
_MAX_TIMEOUT = 300


@dataclass(frozen=True)
class CustomOutputSpec:
    kind: str
    glob: str


@dataclass(frozen=True)
class CustomAdapterSpec:
    id: str
    extensions: tuple[str, ...]
    modes: tuple[str, ...]
    priority: str
    command: str
    env: str
    args: tuple[str, ...]
    stdout_to_text: bool
    timeout_seconds: int
    outputs: tuple[CustomOutputSpec, ...]
    install_hint: str
    manual_alternative: str


@dataclass
class UserConfigResult:
    specs: list[CustomAdapterSpec]
    warnings: list[str]
    config_path: Path
    source: str  # "env" | "default"
    exists: bool


def resolve_config_path() -> tuple[Path, str]:
    """탐색 대상 사용자 어댑터 설정 파일 경로와 출처('env'|'default')를 반환한다."""
    env_val = os.environ.get(CONFIG_ENV_VAR, "").strip()
    if env_val:
        return Path(env_val).expanduser(), "env"
    return Path.home() / ".config" / "job-manager" / "extractors.json", "default"


def _has_invalid_braces(arg: str) -> bool:
    """허용 4종 플레이스홀더를 제거한 뒤 남은 중괄호가 있으면 True를 반환한다."""
    stripped = _PLACEHOLDER_TOKEN_RE.sub("", arg)
    return "{" in stripped or "}" in stripped


def _is_safe_relative_glob(pattern: str) -> bool:
    """outputs[].glob이 비어 있지 않은 안전한 상대 글롭인지 검사한다."""
    if not pattern or not pattern.strip():
        return False
    if "\x00" in pattern or "\n" in pattern or "\r" in pattern:
        return False
    if pattern.startswith(("/", "\\")):
        return False
    if len(pattern) >= 2 and pattern[1] == ":" and pattern[0].isalpha():
        return False
    p = Path(pattern)
    if p.anchor:
        return False
    if ".." in p.parts:
        return False
    if ".." in pattern.replace("\\", "/").split("/"):
        return False
    return True


def _validate_adapter_item(
    raw: Any,
    index: int,
    seen_ids: set[str],
    warnings: list[str],
) -> CustomAdapterSpec | None:
    label = f"adapters[{index}]"
    if not isinstance(raw, dict):
        warnings.append(f"extractors.json {label}: 객체가 아니므로 항목을 제외했습니다.")
        return None

    raw_id = raw.get("id")
    if not isinstance(raw_id, str) or not _ID_RE.match(raw_id):
        warnings.append(
            f"extractors.json {label}: 'id'가 유효하지 않아 항목을 제외했습니다(규칙: ^[a-z0-9][a-z0-9_-]{{0,39}}$)."
        )
        return None
    if raw_id in seen_ids:
        warnings.append(f"extractors.json {label}({raw_id}): 중복된 'id'이므로 항목을 제외했습니다.")
        return None
    label = f"adapters[{index}]({raw_id})"

    raw_exts = raw.get("extensions")
    if not isinstance(raw_exts, list) or not raw_exts:
        warnings.append(f"extractors.json {label}: 'extensions'는 1개 이상의 문자열 리스트여야 합니다.")
        return None
    norm_exts: list[str] = []
    seen_exts: set[str] = set()
    for item in raw_exts:
        if not isinstance(item, str):
            warnings.append(f"extractors.json {label}: 'extensions'에 문자열이 아닌 항목이 있어 제외했습니다.")
            return None
        norm = item.strip().lower()
        if not _EXT_RE.match(norm):
            warnings.append(f"extractors.json {label}: 유효하지 않은 확장자({item!r})로 항목을 제외했습니다.")
            return None
        if norm not in seen_exts:
            seen_exts.add(norm)
            norm_exts.append(norm)

    raw_modes = raw.get("modes")
    if raw_modes is None:
        modes = _DEFAULT_MODES
    else:
        if not isinstance(raw_modes, list) or not raw_modes:
            warnings.append(f"extractors.json {label}: 'modes'는 비어 있지 않은 문자열 리스트여야 합니다.")
            return None
        mode_list: list[str] = []
        seen_modes: set[str] = set()
        for m in raw_modes:
            if not isinstance(m, str) or m not in _ALLOWED_MODES:
                warnings.append(f"extractors.json {label}: 허용되지 않은 mode({m!r})로 항목을 제외했습니다.")
                return None
            if m not in seen_modes:
                seen_modes.add(m)
                mode_list.append(m)
        modes = tuple(mode_list)

    raw_priority = raw.get("priority", "prepend")
    if not isinstance(raw_priority, str) or raw_priority not in _ALLOWED_PRIORITIES:
        warnings.append(
            f"extractors.json {label}: 'priority'는 prepend|append|replace 중 하나여야 합니다({raw_priority!r})."
        )
        return None

    raw_cmd = raw.get("command")
    if not isinstance(raw_cmd, str) or not raw_cmd.strip():
        warnings.append(f"extractors.json {label}: 'command'가 비어 있거나 문자열이 아니므로 항목을 제외했습니다.")
        return None
    if any(ch in raw_cmd for ch in ("\n", "\r", "\x00")):
        warnings.append(f"extractors.json {label}: 'command'에 허용되지 않는 제어 문자가 있어 항목을 제외했습니다.")
        return None
    cmd_str = raw_cmd.strip()
    has_drive_prefix = bool(Path(cmd_str).drive) or (
        len(cmd_str) >= 2 and cmd_str[1] == ":" and cmd_str[0].isalpha()
    )
    if ("/" in cmd_str or "\\" in cmd_str or has_drive_prefix) and not Path(cmd_str).is_absolute():
        warnings.append(
            f"extractors.json {label}: 경로 구분자나 드라이브 접두사가 포함된 'command'는 절대 경로여야 합니다({cmd_str!r})."
        )
        return None

    raw_env = raw.get("env", "")
    if not isinstance(raw_env, str):
        warnings.append(f"extractors.json {label}: 'env'는 문자열이어야 합니다.")
        return None
    env_str = raw_env.strip()
    if env_str and not _ENV_RE.match(env_str):
        warnings.append(f"extractors.json {label}: 'env' 환경 변수명이 유효하지 않습니다({env_str!r}).")
        return None

    raw_args = raw.get("args")
    if not isinstance(raw_args, list):
        warnings.append(f"extractors.json {label}: 'args'는 문자열 리스트여야 합니다.")
        return None
    args_list: list[str] = []
    for arg in raw_args:
        if not isinstance(arg, str):
            warnings.append(f"extractors.json {label}: 'args' 요소가 문자열이 아니므로 항목을 제외했습니다.")
            return None
        if "\x00" in arg:
            warnings.append(f"extractors.json {label}: 'args'에 null 바이트가 있어 항목을 제외했습니다.")
            return None
        if _has_invalid_braces(arg):
            warnings.append(
                f"extractors.json {label}: 허용 4종({', '.join(sorted(_ALLOWED_PLACEHOLDERS))}) 외 중괄호가 포함된 'args' 요소({arg!r})로 항목을 제외했습니다."
            )
            return None
        args_list.append(arg)

    raw_stdout_to_text = raw.get("stdout_to_text", False)
    if not isinstance(raw_stdout_to_text, bool):
        warnings.append(f"extractors.json {label}: 'stdout_to_text'는 불리언이어야 합니다.")
        return None

    raw_timeout = raw.get("timeout_seconds", CLI_TIMEOUT_SECONDS)
    if isinstance(raw_timeout, bool) or not isinstance(raw_timeout, int):
        warnings.append(f"extractors.json {label}: 'timeout_seconds'는 정수여야 합니다.")
        return None
    timeout_seconds = raw_timeout
    if timeout_seconds < _MIN_TIMEOUT:
        warnings.append(
            f"extractors.json {label}: timeout_seconds({timeout_seconds})가 최소값 미만이어서 {_MIN_TIMEOUT}초로 조정했습니다."
        )
        timeout_seconds = _MIN_TIMEOUT
    elif timeout_seconds > _MAX_TIMEOUT:
        warnings.append(
            f"extractors.json {label}: timeout_seconds({timeout_seconds})가 상한을 초과해 {_MAX_TIMEOUT}초로 조정했습니다."
        )
        timeout_seconds = _MAX_TIMEOUT

    raw_outputs = raw.get("outputs")
    output_specs: list[CustomOutputSpec] = []
    if raw_outputs is not None:
        if not isinstance(raw_outputs, list):
            warnings.append(f"extractors.json {label}: 'outputs'는 리스트여야 합니다.")
            return None
        for out_idx, out_item in enumerate(raw_outputs):
            if not isinstance(out_item, dict):
                warnings.append(f"extractors.json {label}: outputs[{out_idx}]가 객체가 아니므로 항목을 제외했습니다.")
                return None
            out_kind = out_item.get("kind")
            out_glob = out_item.get("glob")
            if not isinstance(out_kind, str) or out_kind not in _ALLOWED_OUTPUT_KINDS:
                warnings.append(
                    f"extractors.json {label}: outputs[{out_idx}].kind({out_kind!r})가 허용 범위 밖이므로 항목을 제외했습니다."
                )
                return None
            if not isinstance(out_glob, str) or not _is_safe_relative_glob(out_glob):
                warnings.append(
                    f"extractors.json {label}: outputs[{out_idx}].glob({out_glob!r})가 안전하지 않으므로 항목을 제외했습니다."
                )
                return None
            output_specs.append(CustomOutputSpec(kind=out_kind, glob=out_glob))

    raw_install_hint = raw.get("install_hint", "")
    if not isinstance(raw_install_hint, str):
        warnings.append(f"extractors.json {label}: 'install_hint'는 문자열이어야 합니다.")
        return None

    raw_manual_alt = raw.get("manual_alternative", "")
    if not isinstance(raw_manual_alt, str):
        warnings.append(f"extractors.json {label}: 'manual_alternative'는 문자열이어야 합니다.")
        return None

    seen_ids.add(raw_id)
    return CustomAdapterSpec(
        id=raw_id,
        extensions=tuple(norm_exts),
        modes=modes,
        priority=raw_priority,
        command=cmd_str,
        env=env_str,
        args=tuple(args_list),
        stdout_to_text=raw_stdout_to_text,
        timeout_seconds=timeout_seconds,
        outputs=tuple(output_specs),
        install_hint=raw_install_hint.strip(),
        manual_alternative=raw_manual_alt.strip(),
    )


def load_user_config(repo_root: Path) -> UserConfigResult:
    """로컬 사용자 어댑터 설정(extractors.json)을 경계 검사·스키마 검증 후 로드한다."""
    cfg_path, source = resolve_config_path()
    warnings: list[str] = []

    try:
        inside_repo = is_inside_repo(cfg_path, repo_root)
        file_exists = cfg_path.is_file()
    except (OSError, RuntimeError, ValueError) as exc:
        warnings.append(f"사용자 어댑터 설정 경로({cfg_path})를 확인할 수 없어 건너뜁니다: {exc}")
        return UserConfigResult(
            specs=[],
            warnings=warnings,
            config_path=cfg_path,
            source=source,
            exists=False,
        )

    if inside_repo:
        warnings.append(
            f"사용자 어댑터 설정 경로({cfg_path})가 저장소 내부에 있어 기기 경로 유출 방지를 위해 읽기를 거부했습니다."
        )
        return UserConfigResult(
            specs=[],
            warnings=warnings,
            config_path=cfg_path,
            source=source,
            exists=file_exists,
        )

    if not file_exists:
        if source == "env":
            warnings.append(
                f"환경 변수 {CONFIG_ENV_VAR}에 지정된 설정 파일이 존재하지 않습니다: {cfg_path}"
            )
        return UserConfigResult(
            specs=[],
            warnings=warnings,
            config_path=cfg_path,
            source=source,
            exists=False,
        )

    try:
        raw_text = cfg_path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        warnings.append(f"extractors.json을 읽거나 파싱하지 못했습니다({cfg_path}): {exc}")
        return UserConfigResult(
            specs=[],
            warnings=warnings,
            config_path=cfg_path,
            source=source,
            exists=True,
        )

    if not isinstance(data, dict):
        warnings.append(f"extractors.json 루트는 JSON 객체여야 합니다({cfg_path}).")
        return UserConfigResult(
            specs=[],
            warnings=warnings,
            config_path=cfg_path,
            source=source,
            exists=True,
        )

    version = data.get("version")
    if isinstance(version, bool) or version != SUPPORTED_CONFIG_VERSION:
        warnings.append(
            f"extractors.json 'version'은 정수 {SUPPORTED_CONFIG_VERSION}이어야 합니다(현재 값: {version!r})."
        )
        return UserConfigResult(
            specs=[],
            warnings=warnings,
            config_path=cfg_path,
            source=source,
            exists=True,
        )

    adapters = data.get("adapters")
    if not isinstance(adapters, list):
        warnings.append(f"extractors.json 'adapters'는 리스트여야 합니다({cfg_path}).")
        return UserConfigResult(
            specs=[],
            warnings=warnings,
            config_path=cfg_path,
            source=source,
            exists=True,
        )

    specs: list[CustomAdapterSpec] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(adapters):
        parsed = _validate_adapter_item(item, idx, seen_ids, warnings)
        if parsed is not None:
            specs.append(parsed)

    return UserConfigResult(
        specs=specs,
        warnings=warnings,
        config_path=cfg_path,
        source=source,
        exists=True,
    )
