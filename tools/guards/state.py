"""서브프로세스 없는 Git 배치·형제 워크트리 해석 및 세션 상태 저장소."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import time

from .contracts import (
    FAILURE_LOG_FILENAME,
    SCHEMA_VERSION,
    STATE_DIR_NAME,
    RepoLayout,
)

SID_PATTERN = re.compile(r"^[0-9A-Za-z][0-9A-Za-z_.-]{0,127}$")

NOTIFIED_TTL_SECONDS = 7 * 86400
ACK_IDLE_TTL_SECONDS = 90 * 86400
ACK_TOUCH_INTERVAL_SECONDS = 86400
CLEANUP_THROTTLE_SECONDS = 86400
LOG_MAX_BYTES = 100 * 1024

_CLEANUP_MARKER = ".last-cleanup"


def is_valid_sid(sid: str) -> bool:
    """상태 파일명에 안전하게 쓸 수 있는 세션 식별자인지 검사한다."""
    return isinstance(sid, str) and bool(SID_PATTERN.fullmatch(sid))


def _read_text_safe(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _resolve_git_dirs(repo_root: Path) -> tuple[Path | None, Path | None]:
    """git 서브프로세스 없이 .git·commondir에서 (git_dir, git_common_dir)을 구한다."""
    dot_git = repo_root / ".git"
    if dot_git.is_dir():
        resolved = dot_git.resolve()
        return resolved, resolved
    if not dot_git.is_file():
        return None, None

    raw = _read_text_safe(dot_git)
    if not raw:
        return None, None
    first_line = raw.splitlines()[0].strip()
    if not first_line.lower().startswith("gitdir:"):
        return None, None
    gitdir_val = first_line[len("gitdir:") :].strip()
    if not gitdir_val:
        return None, None

    git_dir_candidate = Path(gitdir_val)
    if not git_dir_candidate.is_absolute():
        git_dir_candidate = repo_root / git_dir_candidate
    git_dir = git_dir_candidate.resolve()

    commondir_file = git_dir / "commondir"
    commondir_raw = _read_text_safe(commondir_file)
    if commondir_raw:
        commondir_val = commondir_raw.splitlines()[0].strip()
        if commondir_val:
            common_candidate = Path(commondir_val)
            if not common_candidate.is_absolute():
                common_candidate = git_dir / common_candidate
            return git_dir, common_candidate.resolve()

    return git_dir, git_dir


def _resolve_worktree_roots(
    repo_root: Path,
    git_common_dir: Path | None,
) -> tuple[Path, ...]:
    """<git-common-dir>에 연결된 주·형제 worktree 루트를 서브프로세스 없이 수집한다."""
    roots: dict[str, Path] = {}

    def _add(candidate: Path) -> None:
        try:
            resolved = candidate.resolve()
        except OSError:
            return
        if resolved.exists():
            roots[os.path.normcase(str(resolved))] = resolved

    _add(repo_root)
    if git_common_dir is None:
        return tuple(roots.values())

    if git_common_dir.name == ".git":
        _add(git_common_dir.parent)

    worktrees_dir = git_common_dir / "worktrees"
    if worktrees_dir.is_dir():
        try:
            entries = list(worktrees_dir.iterdir())
        except OSError:
            entries = []
        for entry in entries:
            if not entry.is_dir():
                continue
            gitdir_file = entry / "gitdir"
            raw = _read_text_safe(gitdir_file)
            if not raw:
                continue
            val = raw.splitlines()[0].strip()
            if not val:
                continue
            target = Path(val)
            if not target.is_absolute():
                target = entry / target
            try:
                wt_root = target.resolve().parent
            except OSError:
                continue
            _add(wt_root)

    return tuple(sorted(roots.values(), key=lambda p: os.path.normcase(str(p))))


def _read_branch_name(git_dir: Path | None) -> str | None:
    """<git-dir>/HEAD에서 명명된 브랜치명을 읽는다(detached HEAD·비-git은 None)."""
    if git_dir is None:
        return None
    raw = _read_text_safe(git_dir / "HEAD")
    if not raw:
        return None
    first = raw.splitlines()[0].strip()
    prefix = "ref: refs/heads/"
    if first.startswith(prefix):
        name = first[len(prefix) :].strip()
        return name or None
    return None


def parse_core_hooks_path(config_text: str) -> str | None:
    """Git config의 중복 키·값 없는 키에 내성 있는 수동 [core] 섹션 줄 파서."""
    in_core = False
    value: str | None = None
    for raw_line in config_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith(";"):
            continue
        if line.startswith("["):
            end_idx = line.find("]")
            if end_idx != -1:
                header = line[1:end_idx].strip()
                # 서브섹션([core "sub"]) 제외, 정확히 [core]만 일치
                in_core = header.lower() == "core"
            continue
        if not in_core:
            continue
        if "=" not in line:
            continue
        key, val = line.split("=", 1)
        if key.strip().lower() != "hookspath":
            continue
        # 인라인 주석 제거(따옴표 밖 # 또는 ;)
        cleaned = _strip_git_config_value(val.strip())
        value = cleaned
    return value


def _strip_git_config_value(raw: str) -> str:
    if not raw:
        return ""
    if raw[0] == '"':
        out: list[str] = []
        escaped = False
        for ch in raw[1:]:
            if escaped:
                out.append(ch)
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                break
            else:
                out.append(ch)
        return "".join(out)
    for idx, ch in enumerate(raw):
        if ch in ("#", ";"):
            return raw[:idx].strip()
    return raw.strip()


def _read_hooks_path(
    git_dir: Path | None,
    git_common_dir: Path | None,
) -> str | None:
    if git_common_dir is None:
        return None
    result: str | None = None
    common_cfg = _read_text_safe(git_common_dir / "config")
    if common_cfg is not None:
        parsed = parse_core_hooks_path(common_cfg)
        if parsed is not None:
            result = parsed
    if git_dir is not None:
        wt_cfg = _read_text_safe(git_dir / "config.worktree")
        if wt_cfg is not None:
            parsed_wt = parse_core_hooks_path(wt_cfg)
            if parsed_wt is not None:
                result = parsed_wt
    return result


def resolve_repo_layout(repo_root: Path) -> RepoLayout:
    """주입받은 repo_root 기준으로 Git 경로·상태 폴더·형제 워크트리를 해석한다."""
    root = repo_root.resolve()
    git_dir, git_common_dir = _resolve_git_dirs(root)
    is_git = git_common_dir is not None
    if git_common_dir is not None:
        state_dir = git_common_dir / STATE_DIR_NAME
    else:
        import hashlib
        import tempfile

        digest = hashlib.sha256(str(root).encode("utf-8")).hexdigest()[:16]
        state_dir = Path(tempfile.gettempdir()) / STATE_DIR_NAME / digest

    worktree_roots = _resolve_worktree_roots(root, git_common_dir)
    branch_name = _read_branch_name(git_dir)
    hooks_path = _read_hooks_path(git_dir, git_common_dir)
    return RepoLayout(
        repo_root=root,
        git_dir=git_dir,
        git_common_dir=git_common_dir,
        state_dir=state_dir,
        worktree_roots=worktree_roots,
        branch_name=branch_name,
        is_git=is_git,
        hooks_path=hooks_path,
    )


def notified_path(state_dir: Path, sid: str) -> Path:
    return state_dir / f"notified-claude-{sid}.json"


def tainted_path(state_dir: Path, sid: str) -> Path:
    return state_dir / f"tainted-antigravity-{sid}.json"


def ack_path(state_dir: Path, harness: str, sid: str) -> Path:
    return state_dir / f"ack-{harness}-{sid}.json"


def failure_log_path(state_dir: Path) -> Path:
    return state_dir / FAILURE_LOG_FILENAME


def has_valid_state_file(path: Path, expected_harness: str, expected_sid: str) -> bool:
    """notified/ack 상태 파일의 JSON 스키마(schema_version·harness·sid)를 검증한다."""
    raw = _read_text_safe(path)
    if not raw:
        return False
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return False
    if not isinstance(data, dict):
        return False
    sv = data.get("schema_version")
    if type(sv) is not int or sv != SCHEMA_VERSION:  # noqa: E721
        return False
    return (
        data.get("harness") == expected_harness
        and data.get("sid") == expected_sid
    )


def has_tainted(state_dir: Path, sid: str) -> bool:
    """tainted 파일은 0바이트·손상 여부와 무관하게 존재 자체만으로 봉인으로 판정한다."""
    return tainted_path(state_dir, sid).exists()


def touch_ack_if_stale(path: Path, now: float | None = None) -> None:
    """ack 히트 시 하루 1회 이하 best-effort로 mtime을 갱신해 장기 대화를 보호한다."""
    current = time.time() if now is None else now
    try:
        stat = path.stat()
        if current - stat.st_mtime >= ACK_TOUCH_INTERVAL_SECONDS:
            os.utime(path, (current, current))
    except OSError:
        pass


def write_state_file(path: Path, harness: str, sid: str) -> bool:
    """원자적 임시 파일 쓰기 + os.replace로 상태 파일을 기록한다."""
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    payload = {
        "schema_version": SCHEMA_VERSION,
        "harness": harness,
        "sid": sid,
        "created_at": now_iso,
    }
    tmp_path = path.with_name(f".{path.name}.{os.getpid()}.{time.time_ns()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        os.replace(tmp_path, path)
        return True
    except OSError:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return False


def cleanup_expired_states(
    state_dir: Path,
    now: float | None = None,
    *,
    force: bool = False,
) -> None:
    """SessionStart 전용 정리 스캔(tainted-*는 영구 보관, ack 90일, notified 7일)."""
    if not state_dir.is_dir():
        return
    current = time.time() if now is None else now
    marker = state_dir / _CLEANUP_MARKER
    if not force:
        try:
            if marker.exists():
                if current - marker.stat().st_mtime < CLEANUP_THROTTLE_SECONDS:
                    return
        except OSError:
            return

    try:
        entries = list(state_dir.iterdir())
    except OSError:
        return

    for entry in entries:
        name = entry.name
        if not name.endswith(".json"):
            continue
        if name.startswith("tainted-"):
            # 영구 보관: 자동 삭제 제외
            continue
        if name.startswith("notified-claude-"):
            ttl = NOTIFIED_TTL_SECONDS
        elif name.startswith("ack-"):
            ttl = ACK_IDLE_TTL_SECONDS
        else:
            continue
        try:
            age = current - entry.stat().st_mtime
            if age > ttl:
                entry.unlink()
        except OSError:
            continue

    try:
        marker.write_text(f"{int(current)}\n", encoding="utf-8", newline="\n")
        os.utime(marker, (current, current))
    except OSError:
        pass


def append_failure_log(
    state_dir: Path,
    harness: str,
    event: str,
    code: str,
    message: str,
) -> None:
    """장애 진단 로그를 100KB 회전 상한으로 best-effort 기록한다(예외 삼킴)."""
    clean_msg = " ".join(str(message).splitlines()).strip()
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    line = f"[{stamp}] [{harness}/{event}] [{code}] {clean_msg}\n"
    log_file = failure_log_path(state_dir)
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        with log_file.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(line)
        size = log_file.stat().st_size
        if size > LOG_MAX_BYTES:
            data = log_file.read_bytes()
            half = data[len(data) // 2 :]
            nl = half.find(b"\n")
            if nl != -1 and nl + 1 < len(half):
                half = half[nl + 1 :]
            tmp = log_file.with_name(
                f".{log_file.name}.{os.getpid()}.{time.time_ns()}.tmp"
            )
            tmp.write_bytes(half)
            os.replace(tmp, log_file)
    except OSError:
        pass
