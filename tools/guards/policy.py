"""세션 시작 개인정보 가드 순수 정책 엔진(외부 IO·하네스 포맷 독립)."""
from __future__ import annotations

from .contracts import (
    EVENT_PRE_TOOL,
    EVENT_PROMPT,
    EVENT_SESSION_START,
    HARNESS_ANTIGRAVITY,
    HARNESS_CLAUDE,
    RISK_CONFIG_FILENAME,
    GuardDecision,
    HookRequest,
    RepoLayout,
    RiskConfig,
)
from .path_guard import evaluate_tool_protection

CLAUDE_CANCEL_WORDS = frozenset(
    {"취소", "중단", "그만", "안 함", "안함", "cancel", "stop", "abort"}
)

ANTIGRAVITY_ACK_WORDS = frozenset(
    {"확인", "확인했습니다", "확인함", "동의", "동의합니다", "ack", "ok", "proceed"}
)

ANTIGRAVITY_ACK_MAX_LEN = 20

TIER1_BLOCK_MESSAGE = (
    "[의도된 보호 차단] 이 차단은 오류나 버그가 아니라 사용자를 보호하기 위한 영구 안전장치입니다. "
    "에이전트는 고위험 설정 파일(.job-manager.risk.json)이나 세션 가드 상태 파일을 직접 수정·삭제·우회하거나 "
    "셸로 접근해서는 안 됩니다(설정 내용 확인은 Read/read_file 전용 읽기 도구만 허용). "
    "변경이 필요하면 사용자 본인이 에이전트 밖에서 편집기·터미널로 직접 수정하도록 안내하세요."
)

TIER2_BLOCK_MESSAGE = (
    "[의도된 보호 차단] 이 차단은 오류나 버그가 아니라 사용자를 보호하기 위한 의도된 안전장치입니다. "
    "에이전트가 훅·가드 코드를 임의로 수정하거나 우회해서는 안 됩니다. "
    "하네스 개발·유지보수를 위해 수정이 필요하다면, 사용자가 직접 main 등 명명된 비-personal/* 브랜치 "
    "워크트리 루트의 .job-manager.risk.json에서 \"allow_agent_hook_edit\": true 로 설정한 뒤 다시 지시하도록 "
    "안내하세요(personal/* 브랜치·detached HEAD·비-git 복사본에서는 true여도 거부되며, "
    "에이전트는 이 설정 파일을 수정할 수 없습니다)."
)

TIER2_BRANCH_BLOCK_MESSAGE = (
    "[의도된 보호 차단] .job-manager.risk.json에 allow_agent_hook_edit가 켜져 있지만, "
    "현재 위치(personal/* 브랜치, detached HEAD, 또는 비-git 복사본)에서는 하네스·훅 코드 수정이 "
    "허용되지 않습니다. 공유용 main 등 명명된 비-personal/* 브랜치 워크트리에서 작업하도록 사용자에게 안내하세요."
)

UNACKED_TOOL_BLOCK_MESSAGE = (
    "[의도된 보호 차단] 이 세션의 개인정보 전송 고지 확인(ack)이 아직 완료되지 않아 도구 실행을 차단했습니다. "
    "먼저 세션 시작 고지 절차를 마친 뒤 작업을 이어가세요."
)

INVALID_SID_BLOCK_MESSAGE = (
    "[의도된 보호 차단] 유효한 세션 식별자를 확인할 수 없어 안전을 위해 차단했습니다. "
    "세션을 다시 열어 주세요."
)

_NOTICE_BODY = (
    "[job_manager 세션 시작 개인정보 보호 고지 — 1회 확인]\n\n"
    "1. LLM 프로바이더 전송: 이 세션에서 입력하는 대화, 첨부 파일, 인박스(originals/, for-agent/) 및\n"
    "   에이전트가 읽는 모든 로컬 파일은 현재 연결된 LLM 프로바이더로 전송됩니다.\n"
    "2. 사용자 책임: 개인정보를 어디까지 공유할지, 무엇을 어떻게 마스킹·검열할지 결정하고 수행할\n"
    "   책임은 전적으로 이용자 본인에게 있습니다.\n"
    "3. 인박스·첨부 사전 확인: originals/·for-agent/ 파일을 처리하게 하거나 채팅창에 파일·텍스트를\n"
    "   직접 첨부하기 전에 주민등록번호·상세 주소·연락처·증명서 발급번호 등 불필요한 민감정보가\n"
    "   마스킹·제외되었는지 먼저 확인하세요(체크리스트: guides/privacy-and-branches.md).\n"
    "4. 고위험 설정(선택): 이 위험과 책임을 이해한 상태에서 매 세션 확인을 끄고 싶다면, 사용자가 직접\n"
    f"   저장소 루트의 {RISK_CONFIG_FILENAME} 에 "
    '{"schema_version": 1, "disable_session_privacy_gate": true}\n'
    "   를 작성해 해제할 수 있습니다(에이전트는 이 파일을 수정할 수 없습니다)."
)

_CLAUDE_NOTICE_FOOTER = (
    "▶ [Claude Code] 위 내용을 확인하셨다면 다음 메시지를 보내 작업을 진행하세요. "
    "(이번 턴은 전송 전 폐기되었습니다. 다음 메시지는 가드가 해제되어 그대로 LLM으로 전송되므로 "
    '마스킹 여부를 확인한 뒤 보내세요. 진행하지 않으려면 정확히 "취소"/"cancel"만 입력하거나 세션을 닫으세요.)'
)

_ANTIGRAVITY_NOTICE_FOOTER = (
    "▶ [Antigravity] 이번 1턴 입력은 모델로 전송되지 않았습니다. 다만 Antigravity에서는 "
    "차단된 1턴 입력이 대화 기록에 남아 같은 세션에서 2턴을 이어가면 1턴 내용이 LLM으로 "
    "함께 전송되므로, 유출 방지를 위해 이 세션을 봉인했습니다. 이 세션을 닫고 새 세션을 열어 "
    '첨부 없이 "확인"(또는 "확인했습니다"/"동의"/"ack"/"ok")만 먼저 입력해 시작해 주세요.'
)

_ANTIGRAVITY_TAINTED_MESSAGE = (
    "[job_manager 세션 봉인 안내]\n"
    "이 Antigravity 세션은 1턴 일반 입력이 대화 기록에 남아 있어, 같은 세션에서 2턴을 "
    "진행하면 1턴 내용이 LLM으로 함께 전송되는 플랫폼 특성 때문에 영구 봉인되었습니다.\n"
    "이 세션을 닫고 새 세션을 열어 파일 첨부 없이 "
    '"확인"(또는 "확인했습니다"/"동의"/"ack"/"ok")만 먼저 입력해 시작해 주세요.\n'
    "(동작 이유·해제 설정 안내: guides/privacy-and-branches.md)"
)


def _normalize_short_utterance(text: str) -> str:
    return text.strip().rstrip(".!?").strip().lower()


def is_pure_antigravity_ack(text: str) -> bool:
    """Antigravity 1턴 즉시 통과 조건: 순수 확인어, 20자 이하, 줄바꿈·경로 구분자 없음."""
    if not isinstance(text, str):
        return False
    if "\n" in text or "\r" in text or "/" in text or "\\" in text:
        return False
    stripped = text.strip()
    if not stripped or len(stripped) > ANTIGRAVITY_ACK_MAX_LEN:
        return False
    return _normalize_short_utterance(stripped) in ANTIGRAVITY_ACK_WORDS


def is_claude_cancel_or_empty(text: str) -> bool:
    """Claude Code 2턴 차단 유지 조건: 빈 문자열 또는 정확 일치 취소어."""
    if not isinstance(text, str):
        return True
    norm = _normalize_short_utterance(text)
    return not norm or norm in CLAUDE_CANCEL_WORDS


def _collect_status_warnings(
    harness: str,
    layout: RepoLayout,
    config: RiskConfig,
    *,
    include_hooks_path_warning: bool,
) -> list[str]:
    lines: list[str] = []
    if config.allow_agent_hook_edit:
        lines.append(
            "[경고] allow_agent_hook_edit가 켜져 있습니다(개발 종료 후 false로 되돌리세요)."
        )
    lines.extend(config.warnings)
    if (
        include_hooks_path_warning
        and harness == HARNESS_ANTIGRAVITY
        and layout.is_git
        and layout.hooks_path != ".githooks"
    ):
        lines.append(
            "[주의] .githooks가 비활성입니다. git config core.hooksPath .githooks 를 실행하세요."
        )
    return lines


def _build_session_start_banner(
    harness: str,
    layout: RepoLayout,
    config: RiskConfig,
) -> str:
    lines: list[str] = []
    if config.disable_session_privacy_gate:
        lines.append(
            f"[경고] {RISK_CONFIG_FILENAME}에서 disable_session_privacy_gate가 켜져 있습니다"
            "(세션 시작 개인정보 확인 생략 중)."
        )
    elif harness == HARNESS_CLAUDE:
        lines.append(
            "[job_manager] 세션 시작 개인정보 보호 가드가 켜져 있습니다(첫 입력 시 1회 확인)."
        )
    else:
        lines.append(
            "[job_manager] 세션 시작 개인정보 보호 가드가 켜져 있습니다. "
            "대화·첨부·읽은 파일은 연결된 LLM 프로바이더로 전송되며 마스킹 책임은 이용자 본인에게 있습니다. "
            '첫 메시지로 파일 첨부 없이 "확인"(또는 "확인했습니다"/"동의"/"ack"/"ok")만 먼저 입력해 세션을 여세요.'
        )

    lines.extend(
        _collect_status_warnings(
            harness, layout, config, include_hooks_path_warning=True
        )
    )
    return "\n".join(lines)


def build_notice_message(harness: str, warnings: list[str]) -> str:
    footer = (
        _CLAUDE_NOTICE_FOOTER
        if harness == HARNESS_CLAUDE
        else _ANTIGRAVITY_NOTICE_FOOTER
    )
    parts = [_NOTICE_BODY]
    if warnings:
        parts.append("\n".join(warnings))
    parts.append(footer)
    return "\n\n".join(parts)


def evaluate_policy(
    req: HookRequest,
    layout: RepoLayout,
    config: RiskConfig,
    *,
    sid_valid: bool,
    has_ack: bool,
    has_notified: bool,
    has_tainted: bool,
) -> GuardDecision:
    """하네스·이벤트·상태에 따른 순수 정책 판정을 수행한다."""
    if req.event == EVENT_SESSION_START:
        banner = _build_session_start_banner(req.harness, layout, config)
        return GuardDecision(allow=True, banner=banner)

    if req.event == EVENT_PRE_TOOL:
        # 독립 경로: T_PATH -> T_CFG -> T_ACK (상태 파일 미생성)
        tier, code = evaluate_tool_protection(
            req.tool_name,
            req.tool_input,
            layout,
            config,
            cwd=req.cwd,
        )
        if tier == 1:
            return GuardDecision(allow=False, reason=TIER1_BLOCK_MESSAGE)
        if tier == 2:
            msg = (
                TIER2_BRANCH_BLOCK_MESSAGE
                if code == "tier2_branch"
                else TIER2_BLOCK_MESSAGE
            )
            return GuardDecision(allow=False, reason=msg)
        if config.disable_session_privacy_gate:
            return GuardDecision(allow=True)
        if not sid_valid:
            return GuardDecision(allow=False, reason=INVALID_SID_BLOCK_MESSAGE)
        if not has_ack:
            return GuardDecision(allow=False, reason=UNACKED_TOOL_BLOCK_MESSAGE)
        return GuardDecision(allow=True)

    if req.event == EVENT_PROMPT:
        warnings = _collect_status_warnings(
            req.harness, layout, config, include_hooks_path_warning=False
        )
        if not sid_valid:
            return GuardDecision(allow=False, reason=INVALID_SID_BLOCK_MESSAGE)

        if config.disable_session_privacy_gate:
            # ack 미존재 시에만 best-effort 기록(worktree 하위 세션 상속용)
            return GuardDecision(
                allow=True,
                warnings=tuple(warnings),
                mark_ack=not has_ack,
                ack_best_effort=True,
            )

        if has_ack:
            return GuardDecision(allow=True, warnings=tuple(warnings))

        if req.harness == HARNESS_CLAUDE:
            if has_notified and not is_claude_cancel_or_empty(req.prompt_text):
                return GuardDecision(
                    allow=True,
                    warnings=tuple(warnings),
                    mark_ack=True,
                )
            return GuardDecision(
                allow=False,
                reason=build_notice_message(HARNESS_CLAUDE, warnings),
                mark_notified=not has_notified,
            )

        if req.harness == HARNESS_ANTIGRAVITY:
            if has_tainted:
                reason = _ANTIGRAVITY_TAINTED_MESSAGE
                if warnings:
                    reason = reason + "\n\n" + "\n".join(warnings)
                return GuardDecision(allow=False, reason=reason)
            if is_pure_antigravity_ack(req.prompt_text):
                return GuardDecision(
                    allow=True,
                    warnings=tuple(warnings),
                    mark_ack=True,
                )
            return GuardDecision(
                allow=False,
                reason=build_notice_message(HARNESS_ANTIGRAVITY, warnings),
                mark_tainted=True,
            )

    return GuardDecision(allow=False, reason=INVALID_SID_BLOCK_MESSAGE)
