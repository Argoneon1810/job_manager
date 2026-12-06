"""하네스별 훅 입출력 JSON 어댑터 (ClaudeCodeAdapter / AntigravityAdapter)."""
from __future__ import annotations

import json
from pathlib import Path

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

from .contracts import (
    EVENT_PRE_TOOL,
    EVENT_PROMPT,
    EVENT_SESSION_START,
    HARNESS_ANTIGRAVITY,
    HARNESS_CLAUDE,
    GuardDecision,
    HarnessAdapter,
    HookRequest,
)

_FALLBACK_START_MSG = "[주의] 세션 가드 초기화 오류(guard-failures.log 확인)"
_FALLBACK_BLOCK_MSG = (
    "[주의] 세션 가드 내부 오류로 안전을 위해 차단했습니다(guard-failures.log 확인)."
)


def _dump_json(obj: dict[str, Any]) -> str:
    return json.dumps(obj, ensure_ascii=False)


def _extract_cwd(payload: dict[str, Any]) -> Path | None:
    raw = payload.get("cwd")
    if isinstance(raw, str) and raw.strip():
        return Path(raw.strip())
    return None


class ClaudeCodeAdapter:
    """Claude Code 네이티브 훅 JSON 입출력 어댑터."""

    harness = HARNESS_CLAUDE

    def parse_request(self, event: str, payload: dict[str, Any]) -> HookRequest:
        sid = payload.get("session_id")
        session_id = sid.strip() if isinstance(sid, str) else ""
        prompt_raw = payload.get("prompt")
        prompt_text = prompt_raw if isinstance(prompt_raw, str) else ""
        tool_raw = payload.get("tool_name")
        tool_name = tool_raw if isinstance(tool_raw, str) else ""
        tool_in_raw = payload.get("tool_input")
        tool_input = tool_in_raw if isinstance(tool_in_raw, dict) else {}
        return HookRequest(
            harness=self.harness,
            event=event,
            session_id=session_id,
            prompt_text=prompt_text,
            tool_name=tool_name,
            tool_input=tool_input,
            cwd=_extract_cwd(payload),
        )

    def format_response(self, event: str, decision: GuardDecision) -> str | None:
        if event == EVENT_SESSION_START:
            banner = decision.banner or _FALLBACK_START_MSG
            return _dump_json(
                {
                    "systemMessage": banner,
                    "hookSpecificOutput": {
                        "hookEventName": "SessionStart",
                        "additionalContext": banner,
                    },
                }
            )
        if event == EVENT_PROMPT:
            if not decision.allow:
                return _dump_json({"decision": "block", "reason": decision.reason})
            if decision.warnings:
                return _dump_json(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "UserPromptSubmit",
                            "additionalContext": "\n".join(decision.warnings),
                        }
                    }
                )
            return None
        if event == EVENT_PRE_TOOL:
            if not decision.allow:
                return _dump_json(
                    {
                        "hookSpecificOutput": {
                            "hookEventName": "PreToolUse",
                            "permissionDecision": "deny",
                            "permissionDecisionReason": decision.reason,
                        }
                    }
                )
            return None
        return self.format_fallback_response(event)

    def format_fallback_response(self, event: str) -> str | None:
        if event == EVENT_SESSION_START:
            return _dump_json(
                {
                    "systemMessage": _FALLBACK_START_MSG,
                    "hookSpecificOutput": {
                        "hookEventName": "SessionStart",
                        "additionalContext": _FALLBACK_START_MSG,
                    },
                }
            )
        if event == EVENT_PROMPT:
            return _dump_json({"decision": "block", "reason": _FALLBACK_BLOCK_MSG})
        return _dump_json(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "deny",
                    "permissionDecisionReason": _FALLBACK_BLOCK_MSG,
                }
            }
        )


class AntigravityAdapter:
    """Google Antigravity 네이티브 훅 JSON 입출력 어댑터."""

    harness = HARNESS_ANTIGRAVITY

    def parse_request(self, event: str, payload: dict[str, Any]) -> HookRequest:
        has_root_key = "rootConversationId" in payload
        root_cid = payload.get("rootConversationId")
        cid = payload.get("conversationId")
        missing_root_cid = False

        if isinstance(root_cid, str) and root_cid.strip():
            session_id = root_cid.strip()
        else:
            session_id = cid.strip() if isinstance(cid, str) else ""
            if not has_root_key and session_id:
                missing_root_cid = True

        prompt_raw = payload.get("lastUserInput")
        prompt_text = prompt_raw if isinstance(prompt_raw, str) else ""

        tool_call = payload.get("toolCall")
        if isinstance(tool_call, dict):
            tool_raw = tool_call.get("name")
            tool_name = tool_raw if isinstance(tool_raw, str) else ""
            args_raw = tool_call.get("args")
            tool_input = args_raw if isinstance(args_raw, dict) else {}
        else:
            tool_name = ""
            tool_input = {}

        return HookRequest(
            harness=self.harness,
            event=event,
            session_id=session_id,
            prompt_text=prompt_text,
            tool_name=tool_name,
            tool_input=tool_input,
            cwd=_extract_cwd(payload),
            missing_root_cid=missing_root_cid,
        )

    def format_response(self, event: str, decision: GuardDecision) -> str | None:
        if event == EVENT_SESSION_START:
            banner = decision.banner or _FALLBACK_START_MSG
            return _dump_json(
                {
                    "injectSteps": [
                        {
                            "systemMessage": {
                                "systemMessage": "",
                                "metadata": {"user_markdown": banner},
                            }
                        }
                    ]
                }
            )
        if event == EVENT_PROMPT:
            if not decision.allow:
                return _dump_json(
                    {
                        "injectSteps": [
                            {"errorMessage": {"userMessage": decision.reason}}
                        ],
                        "terminationBehavior": "terminate",
                    }
                )
            steps: list[dict[str, Any]] = []
            if decision.warnings:
                steps.append(
                    {
                        "systemMessage": {
                            "systemMessage": "",
                            "metadata": {
                                "user_markdown": "\n".join(decision.warnings)
                            },
                        }
                    }
                )
            return _dump_json({"injectSteps": steps, "terminationBehavior": ""})
        if event == EVENT_PRE_TOOL:
            if not decision.allow:
                return _dump_json({"decision": "deny", "reason": decision.reason})
            return _dump_json({"decision": "allow"})
        return self.format_fallback_response(event)

    def format_fallback_response(self, event: str) -> str | None:
        if event == EVENT_SESSION_START:
            return _dump_json(
                {
                    "injectSteps": [
                        {
                            "systemMessage": {
                                "systemMessage": "",
                                "metadata": {"user_markdown": _FALLBACK_START_MSG},
                            }
                        }
                    ]
                }
            )
        if event == EVENT_PROMPT:
            return _dump_json(
                {
                    "injectSteps": [
                        {"errorMessage": {"userMessage": _FALLBACK_BLOCK_MSG}}
                    ],
                    "terminationBehavior": "terminate",
                }
            )
        return _dump_json({"decision": "deny", "reason": _FALLBACK_BLOCK_MSG})


def get_adapter(harness: str) -> HarnessAdapter:
    """하네스 이름에 맞는 어댑터 인스턴스를 반환한다."""
    if harness == HARNESS_CLAUDE:
        return ClaudeCodeAdapter()
    if harness == HARNESS_ANTIGRAVITY:
        return AntigravityAdapter()
    raise ValueError(f"지원하지 않는 하네스: {harness!r}")
