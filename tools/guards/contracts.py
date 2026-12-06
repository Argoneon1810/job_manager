"""세션 시작 개인정보 가드 공용 불변 데이터 계약 및 프로토콜."""
from __future__ import annotations

from pathlib import Path

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any, Protocol
else:
    Protocol = object

HARNESS_CLAUDE = "claude"
HARNESS_ANTIGRAVITY = "antigravity"
VALID_HARNESSES = frozenset({HARNESS_CLAUDE, HARNESS_ANTIGRAVITY})

EVENT_SESSION_START = "session-start"
EVENT_PROMPT = "prompt"
EVENT_PRE_TOOL = "pre-tool"
VALID_EVENTS = frozenset({EVENT_SESSION_START, EVENT_PROMPT, EVENT_PRE_TOOL})

RISK_CONFIG_FILENAME = ".job-manager.risk.json"
STATE_DIR_NAME = "job-manager-guards"
FAILURE_LOG_FILENAME = "guard-failures.log"

SCHEMA_VERSION = 1


class _FrozenRecord:
    """표준 라이브러리 dataclasses 미임포트 경량 불변 레코드 기반(런타임 기동 40ms+ 절감)."""

    __slots__ = ()

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError(f"{type(self).__name__} is immutable")

    def __eq__(self, other: object) -> bool:
        if type(self) is not type(other):
            return NotImplemented
        return all(getattr(self, f) == getattr(other, f) for f in self.__slots__)

    def __repr__(self) -> str:
        fields = ", ".join(f"{f}={getattr(self, f)!r}" for f in self.__slots__)
        return f"{type(self).__name__}({fields})"


class RiskConfig(_FrozenRecord):
    """로컬 고위험 설정(.job-manager.risk.json) 해석 결과."""

    __slots__ = (
        "disable_session_privacy_gate",
        "allow_agent_hook_edit",
        "warnings",
        "has_error",
    )

    def __init__(
        self,
        disable_session_privacy_gate: bool = False,
        allow_agent_hook_edit: bool = False,
        warnings: tuple[str, ...] = (),
        has_error: bool = False,
    ) -> None:
        object.__setattr__(self, "disable_session_privacy_gate", disable_session_privacy_gate)
        object.__setattr__(self, "allow_agent_hook_edit", allow_agent_hook_edit)
        object.__setattr__(self, "warnings", warnings)
        object.__setattr__(self, "has_error", has_error)


class RepoLayout(_FrozenRecord):
    """Git 서브프로세스 없이 해석한 저장소·워크트리·상태 디렉터리 배치."""

    __slots__ = (
        "repo_root",
        "git_dir",
        "git_common_dir",
        "state_dir",
        "worktree_roots",
        "branch_name",
        "is_git",
        "hooks_path",
    )

    def __init__(
        self,
        repo_root: Path,
        git_dir: Path | None,
        git_common_dir: Path | None,
        state_dir: Path,
        worktree_roots: tuple[Path, ...],
        branch_name: str | None,
        is_git: bool,
        hooks_path: str | None,
    ) -> None:
        object.__setattr__(self, "repo_root", repo_root)
        object.__setattr__(self, "git_dir", git_dir)
        object.__setattr__(self, "git_common_dir", git_common_dir)
        object.__setattr__(self, "state_dir", state_dir)
        object.__setattr__(self, "worktree_roots", worktree_roots)
        object.__setattr__(self, "branch_name", branch_name)
        object.__setattr__(self, "is_git", is_git)
        object.__setattr__(self, "hooks_path", hooks_path)


class HookRequest(_FrozenRecord):
    """하네스 어댑터가 정규화한 훅 입력 요청."""

    __slots__ = (
        "harness",
        "event",
        "session_id",
        "prompt_text",
        "tool_name",
        "tool_input",
        "cwd",
        "missing_root_cid",
    )

    def __init__(
        self,
        harness: str,
        event: str,
        session_id: str,
        prompt_text: str = "",
        tool_name: str = "",
        tool_input: dict[str, Any] | None = None,
        cwd: Path | None = None,
        missing_root_cid: bool = False,
    ) -> None:
        object.__setattr__(self, "harness", harness)
        object.__setattr__(self, "event", event)
        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "prompt_text", prompt_text)
        object.__setattr__(self, "tool_name", tool_name)
        object.__setattr__(self, "tool_input", tool_input)
        object.__setattr__(self, "cwd", cwd)
        object.__setattr__(self, "missing_root_cid", missing_root_cid)


class GuardDecision(_FrozenRecord):
    """순수 정책 엔진의 판정 결과."""

    __slots__ = (
        "allow",
        "reason",
        "banner",
        "warnings",
        "mark_notified",
        "mark_tainted",
        "mark_ack",
        "ack_best_effort",
        "log_code",
        "log_message",
    )

    def __init__(
        self,
        allow: bool,
        reason: str = "",
        banner: str = "",
        warnings: tuple[str, ...] = (),
        mark_notified: bool = False,
        mark_tainted: bool = False,
        mark_ack: bool = False,
        ack_best_effort: bool = False,
        log_code: str = "",
        log_message: str = "",
    ) -> None:
        object.__setattr__(self, "allow", allow)
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "banner", banner)
        object.__setattr__(self, "warnings", warnings)
        object.__setattr__(self, "mark_notified", mark_notified)
        object.__setattr__(self, "mark_tainted", mark_tainted)
        object.__setattr__(self, "mark_ack", mark_ack)
        object.__setattr__(self, "ack_best_effort", ack_best_effort)
        object.__setattr__(self, "log_code", log_code)
        object.__setattr__(self, "log_message", log_message)


class HarnessAdapter(Protocol):
    """하네스별 훅 입출력 JSON 직렬화 교체 축(DIP/OCP)."""

    harness: str

    def parse_request(self, event: str, payload: dict[str, Any]) -> HookRequest:
        """하네스 원시 JSON 페이로드를 공용 HookRequest로 변환한다."""
        ...

    def format_response(self, event: str, decision: GuardDecision) -> str | None:
        """GuardDecision을 하네스 표준 JSON 문자열(또는 무출력 None)로 변환한다."""
        ...

    def format_fallback_response(self, event: str) -> str | None:
        """최상위 예외·파싱 오류 시 fail-safe JSON 응답을 반환한다."""
        ...
