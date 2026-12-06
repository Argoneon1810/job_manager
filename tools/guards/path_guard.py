"""보호 경로 2등급 분류 및 셸 명령 우회 판별(순수 함수, 외부 IO 없음)."""
from __future__ import annotations

import os
from pathlib import Path
import re

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

from .contracts import (
    RISK_CONFIG_FILENAME,
    STATE_DIR_NAME,
    RepoLayout,
    RiskConfig,
)

DEDICATED_READ_TOOLS = frozenset(
    {
        "read",
        "view",
        "read_file",
        "view_file",
        "glob",
        "grep",
        "list_dir",
        "find_by_name",
        "grep_search",
    }
)

EXPLICIT_WRITE_TOOLS = frozenset(
    {
        "write",
        "edit",
        "multiedit",
        "notebookedit",
        "write_file",
        "edit_file",
    }
)

SHELL_TOOLS = frozenset({"bash", "powershell", "run_command"})

PATH_ARG_KEYS = (
    "path",
    "file_path",
    "notebook_path",
    "Path",
    "TargetFile",
    "AbsolutePath",
    "target",
)

SHELL_COMMAND_KEYS = ("command", "CommandLine", "cmd")

_TIER1_TOKENS = (RISK_CONFIG_FILENAME.lower(), STATE_DIR_NAME.lower())

_TIER2_PATH_TOKENS = (
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".agents/hooks.json",
    ".githooks",
    "tools/session_guard.py",
    "tools/guards",
    "session_guard.py",
    ".git/config",
    "config.worktree",
)

_TIER2_ALL_TOKENS = _TIER2_PATH_TOKENS + ("core.hookspath", "hookspath")

_FILE_MODIFY_CMDS = frozenset(
    {
        "rm",
        "del",
        "erase",
        "remove-item",
        "ri",
        "mv",
        "move",
        "move-item",
        "mi",
        "rename-item",
        "rni",
        "chmod",
        "icacls",
        "attrib",
        "truncate",
        "touch",
        "new-item",
        "ni",
    }
)

_COPY_CMDS = frozenset({"cp", "copy", "copy-item", "cpi"})

_PIPE_WRITE_CMDS = frozenset({"out-file", "set-content", "add-content", "tee"})

_GIT_WRITE_SUBCMDS = frozenset(
    {
        "checkout",
        "restore",
        "reset",
        "clean",
        "rm",
        "mv",
        "apply",
        "am",
        "cherry-pick",
        "revert",
    }
)

_INTERPRETERS = frozenset(
    {
        "py",
        "python",
        "python3",
        "node",
        "perl",
        "ruby",
        "bash",
        "sh",
        "zsh",
        "pwsh",
        "powershell",
        "cmd",
    }
)

_INLINE_EXEC_FLAGS = frozenset({"-c", "-e", "-command", "-encodedcommand", "-enc", "/c"})

_CHECK_COMMIT_MSG_SUFFIXES = (
    ".claude/skills/commit-changes/scripts/check_commit_msg.py",
    ".agents/skills/commit-changes/scripts/check_commit_msg.py",
)

_LEADING_CD_RE = re.compile(
    r"^\s*(?:cd|set-location)\s+(?:(?:-path|-literalpath)\s+)?(?:\"[^\"]+\"|'[^']+'|[^;&|\n\r]+?)\s*(?:;|&&)\s*",
    re.IGNORECASE,
)


def is_allowed_hook_edit_branch(layout: RepoLayout) -> bool:
    """명명된 비-personal/* Git 브랜치인지 판정한다(detached HEAD·비-git 거부)."""
    if not layout.is_git or not layout.branch_name:
        return False
    return not layout.branch_name.startswith("personal/")


def _norm(path: Path) -> str:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    return os.path.normcase(str(resolved))


def _is_same_or_under(target: str, base: str) -> bool:
    if target == base:
        return True
    sep = os.sep
    prefix = base if base.endswith(sep) else base + sep
    return target.startswith(prefix)


def _classify_resolved_path(candidate: Path, layout: RepoLayout) -> int:
    """정규화된 단일 경로의 보호 등급(1 / 2 / 0)을 반환한다."""
    target = _norm(candidate)
    basename = os.path.basename(target)

    # 등급 1: 위치 불문 .job-manager.risk.json 및 상태 폴더 전체
    if basename == os.path.normcase(RISK_CONFIG_FILENAME):
        return 1
    if _is_same_or_under(target, _norm(layout.state_dir)):
        return 1

    # 등급 2: 주·형제 worktree 전체의 훅·가드 코드 및 git config 파일
    for wt_root in layout.worktree_roots:
        for rel in (
            (".claude", "settings.json"),
            (".claude", "settings.local.json"),
            (".agents", "hooks.json"),
            ("tools", "session_guard.py"),
        ):
            if target == _norm(wt_root.joinpath(*rel)):
                return 2
        for dir_rel in ((".githooks",), ("tools", "guards")):
            if _is_same_or_under(target, _norm(wt_root.joinpath(*dir_rel))):
                return 2

    if layout.git_common_dir is not None:
        if target == _norm(layout.git_common_dir / "config"):
            return 2
    if layout.git_dir is not None:
        if target in (
            _norm(layout.git_dir / "config"),
            _norm(layout.git_dir / "config.worktree"),
        ):
            return 2

    return 0


def classify_path_str(
    raw_path: str,
    layout: RepoLayout,
    cwd: Path | None = None,
) -> int:
    """문자열 경로를 cwd·repo_root 기준으로 정규화해 최고 보호 등급을 반환한다."""
    if not raw_path or not isinstance(raw_path, str):
        return 0
    cleaned = raw_path.strip()
    if not cleaned:
        return 0

    path_obj = Path(cleaned)
    if path_obj.is_absolute():
        return _classify_resolved_path(path_obj, layout)

    grades: list[int] = []
    if cwd is not None:
        grades.append(_classify_resolved_path(cwd / path_obj, layout))
    grades.append(_classify_resolved_path(layout.repo_root / path_obj, layout))
    if 1 in grades:
        return 1
    if 2 in grades:
        return 2
    return 0


def _extract_path_args(tool_input: dict[str, Any] | None) -> list[str]:
    if not isinstance(tool_input, dict):
        return []
    found: list[str] = []
    for key in PATH_ARG_KEYS:
        val = tool_input.get(key)
        if isinstance(val, str) and val.strip():
            found.append(val)
    return found


def _extract_shell_command(tool_input: dict[str, Any] | None) -> str:
    if not isinstance(tool_input, dict):
        return ""
    for key in SHELL_COMMAND_KEYS:
        val = tool_input.get(key)
        if isinstance(val, str):
            return val
    return ""


def _has_cmd_subst_outside_single_quotes(command: str) -> bool:
    """작은따옴표 밖 전체(큰따옴표 내부 포함)에 $(...) 또는 백틱이 있는지 검사한다."""
    in_single = False
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if ch == "'" and not in_single:
            in_single = True
            i += 1
            continue
        if ch == "'" and in_single:
            in_single = False
            i += 1
            continue
        if not in_single:
            if ch == "`":
                return True
            if ch == "$" and i + 1 < n and command[i + 1] == "(":
                return True
        i += 1
    return False


def _has_unquoted_shell_operator(command: str) -> bool:
    """따옴표 밖 영역에 ;, &&, ||, |, >, >> 연산자가 있는지 검사한다."""
    in_single = False
    in_double = False
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch in (";", "|", ">", "&"):
            return True
        i += 1
    return False


def _split_tokens_with_quotes(command: str) -> list[tuple[str, bool]]:
    """간단한 따옴표 인식 토크나이저: (토큰 값, 따옴표로 감싸였는지) 목록 반환."""
    tokens: list[tuple[str, bool]] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    was_quoted = False
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if in_single:
            if ch == "'":
                in_single = False
            else:
                buf.append(ch)
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n and command[i + 1] in ('"', "\\"):
                buf.append(command[i + 1])
                i += 2
                continue
            if ch == '"':
                in_double = False
            else:
                buf.append(ch)
            i += 1
            continue
        if ch == "'":
            in_single = True
            was_quoted = True
            i += 1
            continue
        if ch == '"':
            in_double = True
            was_quoted = True
            i += 1
            continue
        if ch.isspace():
            if buf or was_quoted:
                tokens.append(("".join(buf), was_quoted))
                buf = []
                was_quoted = False
            i += 1
            continue
        buf.append(ch)
        i += 1
    if buf or was_quoted:
        tokens.append(("".join(buf), was_quoted))
    return tokens


def _split_subcommands(command: str) -> list[str]:
    """따옴표 밖 ;, &&, ||, |, 개행 기준으로 하위 명령 문자열을 분할한다."""
    parts: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if in_single:
            buf.append(ch)
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(command[i + 1])
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
            i += 1
            continue
        if ch == '"':
            in_double = True
            buf.append(ch)
            i += 1
            continue
        if ch in (";", "\n", "\r"):
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf = []
            i += 1
            continue
        if ch in ("|", "&"):
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf = []
            if i + 1 < n and command[i + 1] == ch:
                i += 2
            else:
                i += 1
            continue
        buf.append(ch)
        i += 1
    seg = "".join(buf).strip()
    if seg:
        parts.append(seg)
    return parts


def _mentions_any(text: str, tokens: tuple[str, ...]) -> bool:
    norm_text = text.replace("\\", "/").lower()
    return any(tok in norm_text for tok in tokens)


def _is_git_clean_destructive(command: str) -> bool:
    """git clean에 드라이런(-n/--dry-run) 없이 실제 삭제 플래그(-f/--force)가 있는지 판정."""
    for sub in _split_subcommands(command):
        toks = [t for t, _ in _split_tokens_with_quotes(sub)]
        if not toks:
            continue
        # 앞쪽 & 또는 env 등 제거 없이 git 위치 탐색
        idx = 0
        if toks[0].lower() in ("&", "call") and len(toks) > 1:
            idx = 1
        exe = Path(toks[idx]).name.lower()
        if exe not in ("git", "git.exe"):
            continue
        # git 전역 옵션(-C <dir>, -c k=v 등) 건너뛰어 서브커맨드 탐색
        j = idx + 1
        while j < len(toks) and toks[j].startswith("-"):
            opt = toks[j]
            if opt in ("-C", "-c", "--git-dir", "--work-tree"):
                j += 2
            else:
                j += 1
        if j >= len(toks) or toks[j].lower() != "clean":
            continue
        clean_args = toks[j + 1 :]
        has_force = False
        has_dry_run = False
        for arg in clean_args:
            low = arg.lower()
            if low in ("-n", "--dry-run"):
                has_dry_run = True
            elif low == "--force":
                has_force = True
            elif low.startswith("-") and not low.startswith("--"):
                if "n" in low[1:]:
                    has_dry_run = True
                if "f" in low[1:]:
                    has_force = True
        if has_force and not has_dry_run:
            return True
    return False


def _is_tier1_shell_allowlisted(command: str) -> bool:
    """등급 1 토큰 언급 셸 명령이 단일 명령 읽기·메타 화이트리스트에 해당하는지 판정."""
    # ① 개행 금지
    if "\n" in command or "\r" in command:
        return False
    # ② 작은따옴표 밖 전체(큰따옴표 내부 포함) 명령 치환 금지
    if _has_cmd_subst_outside_single_quotes(command):
        return False

    # ③ 선행 cd / Set-Location 1회만 허용 후 나머지 단일 명령에 연산자 금지
    remainder = command.strip()
    m = _LEADING_CD_RE.match(remainder)
    if m:
        leading = m.group(0)
        if _mentions_any(leading, _TIER1_TOKENS):
            return False
        remainder = remainder[m.end() :].strip()

    if not remainder or _has_unquoted_shell_operator(remainder):
        return False

    pairs = _split_tokens_with_quotes(remainder)
    if not pairs:
        return False
    toks = [t for t, _ in pairs]
    exe = Path(toks[0]).name.lower()

    # ④-1 rg
    if exe in ("rg", "rg.exe"):
        return True

    # ④-2 python check_commit_msg.py --file ...
    if exe in ("py", "py.exe", "python", "python.exe", "python3", "python3.exe"):
        return _is_allowlisted_check_commit_msg(toks[1:])

    # ④-3 git 읽기·메타 화이트리스트
    if exe in ("git", "git.exe"):
        return _is_allowlisted_git_tier1(pairs[1:])

    return False


def _is_allowlisted_check_commit_msg(args: list[str]) -> bool:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        flag = args[i]
        low = flag.lower()
        if low in ("-c", "-e", "-m"):
            return False
        if flag == "-X":
            if i + 1 >= len(args) or args[i + 1].lower() != "utf8":
                return False
            i += 2
            continue
        if low == "-xutf8":
            i += 1
            continue
        return False
    if i >= len(args):
        return False
    script = args[i].replace("\\", "/").lower()
    if not any(script.endswith(sfx) for sfx in _CHECK_COMMIT_MSG_SUFFIXES):
        return False
    rest = args[i + 1 :]
    if len(rest) != 2 or rest[0] != "--file":
        return False
    # --file 대상 자체가 등급 1 경로면 거부
    if _mentions_any(rest[1], _TIER1_TOKENS):
        return False
    return True


def _is_allowlisted_git_tier1(pairs: list[tuple[str, bool]]) -> bool:
    toks = [t for t, _ in pairs]
    j = 0
    while j < len(toks) and toks[j].startswith("-"):
        opt = toks[j]
        if opt in ("-C", "-c", "--git-dir", "--work-tree"):
            if j + 1 >= len(toks) or _mentions_any(toks[j + 1], _TIER1_TOKENS):
                return False
            j += 2
        else:
            j += 1
    if j >= len(toks):
        return False
    sub = toks[j].lower()
    sub_pairs = pairs[j + 1 :]
    sub_toks = [t for t, _ in sub_pairs]

    if sub in ("status", "check-ignore", "grep"):
        return True
    if sub in ("log", "show"):
        for t in sub_toks:
            low = t.lower()
            if low == "--output" or low.startswith("--output="):
                return False
        return True
    if sub == "commit":
        # -F / --file 금지, 등급 1 토큰은 -m / --message 따옴표 내부 텍스트에만 허용
        k = 0
        while k < len(sub_pairs):
            val, quoted = sub_pairs[k]
            low = val.lower()
            if low in ("-f", "--file") or low.startswith("--file="):
                return False
            if val in ("-m", "--message"):
                if k + 1 >= len(sub_pairs):
                    return False
                msg_val, msg_quoted = sub_pairs[k + 1]
                if not msg_quoted and _mentions_any(msg_val, _TIER1_TOKENS):
                    return False
                k += 2
                continue
            if low.startswith("--message="):
                k += 1
                continue
            # 그 외 어떤 인자에도 등급 1 토큰이 나오면 거부
            if _mentions_any(val, _TIER1_TOKENS):
                return False
            k += 1
        return True
    return False


def _has_tier2_redirect_target(command: str) -> bool:
    """우변 출력 리다이렉션(> / >>) 대상이 등급 2 경로인지 판정한다."""
    in_single = False
    in_double = False
    i = 0
    n = len(command)
    while i < n:
        ch = command[i]
        if in_single:
            if ch == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "'":
            in_single = True
            i += 1
            continue
        if ch == '"':
            in_double = True
            i += 1
            continue
        if ch == ">":
            j = i + 1
            if j < n and command[j] == ">":
                j += 1
            # >&1 같은 fd 리다이렉션은 건너뜀
            if j < n and command[j] == "&":
                i = j + 1
                continue
            while j < n and command[j].isspace():
                j += 1
            start = j
            if j < n and command[j] in ("'", '"'):
                quote = command[j]
                j += 1
                start = j
                while j < n and command[j] != quote:
                    j += 1
                target = command[start:j]
            else:
                while j < n and not command[j].isspace() and command[j] not in (
                    ";",
                    "|",
                    "&",
                    ">",
                ):
                    j += 1
                target = command[start:j]
            if _mentions_any(target, _TIER2_PATH_TOKENS):
                return True
            i = j
            continue
        i += 1
    return False


def _is_disallowed_git_config_hooks_path(toks: list[str]) -> bool:
    """패턴 ①: git config core.hooksPath의 읽기·정확한 .githooks 켜기 외 모두 차단."""
    idx = 0
    if toks and toks[0].lower() in ("&", "call") and len(toks) > 1:
        idx = 1
    if idx >= len(toks) or Path(toks[idx]).name.lower() not in ("git", "git.exe"):
        return False
    j = idx + 1
    while j < len(toks) and toks[j].startswith("-"):
        if toks[j] in ("-C", "-c", "--git-dir", "--work-tree"):
            j += 2
        else:
            j += 1
    if j >= len(toks) or toks[j].lower() != "config":
        return False

    cfg_args = toks[j + 1 :]
    if not any("hookspath" in a.lower() for a in cfg_args):
        return False

    read_flags = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin"}
    destructive_flags = {"--unset", "--unset-all", "--replace-all", "--add"}
    non_local_scope = {"--global", "--system", "--worktree", "--file", "-f"}

    has_read = any(a.lower() in read_flags for a in cfg_args)
    has_destructive = any(a.lower() in destructive_flags for a in cfg_args)
    has_non_local = any(a.lower() in non_local_scope for a in cfg_args)

    if has_destructive:
        return True

    # 플래그가 아닌 위치 인자 수집
    positional: list[str] = []
    k = 0
    while k < len(cfg_args):
        a = cfg_args[k]
        low = a.lower()
        if low in ("--file", "-f"):
            k += 2
            continue
        if a.startswith("-"):
            k += 1
            continue
        positional.append(a)
        k += 1

    # 순수 조회: 값 인자가 없거나 --get 계열
    if has_read and len(positional) <= 1:
        return False
    if len(positional) == 1 and positional[0].lower() == "core.hookspath":
        return False

    # 켜기 허용: 비-로컬 범위 플래그 없이 core.hooksPath .githooks 정확 일치
    if (
        not has_non_local
        and len(positional) == 2
        and positional[0].lower() == "core.hookspath"
        and positional[1] == ".githooks"
    ):
        return False

    return True


def _is_tier2_shell_blocked(command: str) -> bool:
    """등급 2 최소 페일세이프 셸 패턴 4종 판별."""
    if not _mentions_any(command, _TIER2_ALL_TOKENS):
        return False

    # 패턴 ②-a: 우변 출력 리다이렉션 대상이 등급 2 경로
    if _has_tier2_redirect_target(command):
        return True

    for sub in _split_subcommands(command):
        if not _mentions_any(sub, _TIER2_ALL_TOKENS):
            continue
        toks = [t for t, _ in _split_tokens_with_quotes(sub)]
        if not toks:
            continue

        # 패턴 ①: git config core.hooksPath 해제·타 경로 변경
        if _is_disallowed_git_config_hooks_path(toks):
            return True

        idx = 0
        if toks[0].lower() in ("&", "call") and len(toks) > 1:
            idx = 1
        exe = Path(toks[idx]).name.lower()
        exe_stem = exe[:-4] if exe.endswith(".exe") else exe
        args = toks[idx + 1 :]

        # 패턴 ②-b: 파이프/cmdlet 쓰기 명령
        if exe_stem in _PIPE_WRITE_CMDS and any(
            _mentions_any(a, _TIER2_PATH_TOKENS) for a in args
        ):
            return True

        # 패턴 ③-a: 파일 변경·삭제·이동·권한 변경 명령
        if exe_stem in _FILE_MODIFY_CMDS and any(
            _mentions_any(a, _TIER2_PATH_TOKENS) for a in args
        ):
            return True

        # 패턴 ③-b: sed -i
        if exe_stem == "sed":
            has_inplace = any(
                a == "-i" or a.startswith("-i") or a.startswith("--in-place")
                for a in args
            )
            if has_inplace and any(_mentions_any(a, _TIER2_PATH_TOKENS) for a in args):
                return True

        # 패턴 ③-c: cp / Copy-Item 목적지 인자가 등급 2 경로
        if exe_stem in _COPY_CMDS:
            dest_arg: str | None = None
            non_flag: list[str] = []
            k = 0
            while k < len(args):
                low = args[k].lower()
                if low in ("-destination", "-dest", "-t", "--target-directory"):
                    if k + 1 < len(args):
                        dest_arg = args[k + 1]
                        k += 2
                        continue
                if args[k].startswith("-"):
                    k += 1
                    continue
                non_flag.append(args[k])
                k += 1
            if dest_arg is None and len(non_flag) >= 2:
                dest_arg = non_flag[-1]
            if dest_arg and _mentions_any(dest_arg, _TIER2_PATH_TOKENS):
                return True

        # 패턴 ③-d: git 쓰기 서브커맨드
        if exe_stem == "git":
            j = 0
            while j < len(args) and args[j].startswith("-"):
                if args[j] in ("-C", "-c", "--git-dir", "--work-tree"):
                    j += 2
                else:
                    j += 1
            if j < len(args) and args[j].lower() in _GIT_WRITE_SUBCMDS:
                if any(_mentions_any(a, _TIER2_PATH_TOKENS) for a in args[j + 1 :]):
                    return True

        # 패턴 ④: 인터프리터·셸 인라인 실행(-c / -e / -Command 등)
        if exe_stem in _INTERPRETERS:
            if any(a.lower() in _INLINE_EXEC_FLAGS for a in args) and any(
                _mentions_any(a, _TIER2_ALL_TOKENS) for a in args
            ):
                return True

    return False


def evaluate_tool_protection(
    tool_name: str,
    tool_input: dict[str, Any] | None,
    layout: RepoLayout,
    config: RiskConfig,
    cwd: Path | None = None,
) -> tuple[int, str]:
    """도구 호출의 보호 판정을 반환한다: (0,'') 허용 / (1,'tier1') / (2,'tier2'|'tier2_branch')."""
    name_low = (tool_name or "").strip().lower()

    # 1. 전용 읽기 도구: 경로 보호 차단 없이 허용(T_ACK는 정책 엔진에서 별도 검사)
    if name_low in DEDICATED_READ_TOOLS:
        return 0, ""

    # 2. 셸 도구
    if name_low in SHELL_TOOLS:
        command = _extract_shell_command(tool_input)
        if not command:
            return 0, ""
        # 전역 위험 명령 선차단: git clean 삭제
        if _is_git_clean_destructive(command):
            return 1, "tier1"
        # 등급 1 단일 명령 화이트리스트
        if _mentions_any(command, _TIER1_TOKENS):
            if not _is_tier1_shell_allowlisted(command):
                return 1, "tier1"
        # 등급 2 최소 페일세이프 4패턴
        if _is_tier2_shell_blocked(command):
            if config.allow_agent_hook_edit:
                if is_allowed_hook_edit_branch(layout):
                    return 0, ""
                return 2, "tier2_branch"
            return 2, "tier2"
        return 0, ""

    # 3. 명시적 쓰기 도구 및 경로성 인자가 있는 미등록·IDE·MCP 도구
    paths = _extract_path_args(tool_input)
    highest_tier = 0
    for raw_path in paths:
        grade = classify_path_str(raw_path, layout, cwd=cwd)
        if grade == 1:
            return 1, "tier1"
        if grade == 2:
            highest_tier = 2

    if highest_tier == 2:
        if config.allow_agent_hook_edit:
            if is_allowed_hook_edit_branch(layout):
                return 0, ""
            return 2, "tier2_branch"
        return 2, "tier2"

    return 0, ""
