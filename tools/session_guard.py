"""job_manager 세션 시작 개인정보 보호 가드 공용 CLI 진입점 (표준 라이브러리 전용).

사용:
  python -X utf8 tools/session_guard.py --hook claude --event session-start|prompt|pre-tool
  python -X utf8 ../tools/session_guard.py --hook antigravity --event session-start|prompt|pre-tool
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
from pathlib import Path

TYPE_CHECKING = False
if TYPE_CHECKING:
    from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from guards import (  # noqa: E402
    EVENT_PRE_TOOL,
    EVENT_PROMPT,
    EVENT_SESSION_START,
    HARNESS_CLAUDE,
    VALID_EVENTS,
    VALID_HARNESSES,
    ack_path,
    append_failure_log,
    cleanup_expired_states,
    evaluate_policy,
    get_adapter,
    has_tainted,
    has_valid_state_file,
    is_valid_sid,
    load_risk_config,
    notified_path,
    resolve_repo_layout,
    tainted_path,
    touch_ack_if_stale,
    write_state_file,
)


def _best_effort_extract_cli(argv: list[str]) -> tuple[str, str]:
    """argparse 실패 시 sys.argv에서 유효한 --hook/--event를 best-effort 추출한다."""
    hook: str | None = None
    event: str | None = None
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--hook" and i + 1 < len(argv):
            val = argv[i + 1].strip()
            if val in VALID_HARNESSES:
                hook = val
            i += 2
            continue
        if tok.startswith("--hook="):
            val = tok.split("=", 1)[1].strip()
            if val in VALID_HARNESSES:
                hook = val
            i += 1
            continue
        if tok == "--event" and i + 1 < len(argv):
            val = argv[i + 1].strip()
            if val in VALID_EVENTS:
                event = val
            i += 2
            continue
        if tok.startswith("--event="):
            val = tok.split("=", 1)[1].strip()
            if val in VALID_EVENTS:
                event = val
            i += 1
            continue
        i += 1
    return hook or HARNESS_CLAUDE, event or EVENT_PRE_TOOL


def _parse_strict_cli(argv: list[str]) -> tuple[str, str]:
    """argparse 미임포트 경량 엄격 파서(--hook, --event 두 인자만 허용, 오입력 시 ValueError)."""
    hook: str | None = None
    event: str | None = None
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--hook":
            if i + 1 >= len(argv):
                raise ValueError("--hook 값이 필요합니다.")
            hook = argv[i + 1].strip()
            i += 2
            continue
        if tok.startswith("--hook="):
            hook = tok.split("=", 1)[1].strip()
            i += 1
            continue
        if tok == "--event":
            if i + 1 >= len(argv):
                raise ValueError("--event 값이 필요합니다.")
            event = argv[i + 1].strip()
            i += 2
            continue
        if tok.startswith("--event="):
            event = tok.split("=", 1)[1].strip()
            i += 1
            continue
        raise ValueError(f"알 수 없는 CLI 인자: {tok!r}")

    if hook not in VALID_HARNESSES:
        raise ValueError(f"유효하지 않은 --hook 값: {hook!r}")
    if event not in VALID_EVENTS:
        raise ValueError(f"유효하지 않은 --event 값: {event!r}")
    return hook, event


def _parse_stdin_json(raw_stdin: str) -> dict[str, Any]:
    text = raw_stdin.strip()
    if not text:
        return {}
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("stdin JSON 최상위가 객체가 아닙니다.")
    return parsed


def execute_guard(
    harness: str,
    event: str,
    raw_stdin: str,
    repo_root: Path,
) -> str | None:
    """2단계 부트스트랩 실행 코어: 조립(레이아웃·설정·어댑터) 후 순수 정책을 적용한다."""
    layout = resolve_repo_layout(repo_root)
    config = load_risk_config(layout.repo_root)
    adapter = get_adapter(harness)

    if config.has_error and config.warnings:
        append_failure_log(
            layout.state_dir, harness, event, "config_error", "; ".join(config.warnings)
        )

    payload = _parse_stdin_json(raw_stdin)
    req = adapter.parse_request(event, payload)

    if req.missing_root_cid:
        append_failure_log(
            layout.state_dir,
            harness,
            event,
            "missing_root_cid",
            "Antigravity payload lacked rootConversationId; fell back to conversationId.",
        )

    if event == EVENT_SESSION_START:
        cleanup_expired_states(layout.state_dir)

    sid_valid = is_valid_sid(req.session_id)
    has_ack_flag = False
    has_notified_flag = False
    has_tainted_flag = False

    if sid_valid and event != EVENT_SESSION_START:
        ack_file = ack_path(layout.state_dir, harness, req.session_id)
        has_ack_flag = has_valid_state_file(ack_file, harness, req.session_id)
        if has_ack_flag:
            touch_ack_if_stale(ack_file)
        if event == EVENT_PROMPT:
            if harness == HARNESS_CLAUDE:
                noti_file = notified_path(layout.state_dir, req.session_id)
                has_notified_flag = has_valid_state_file(
                    noti_file, harness, req.session_id
                )
            else:
                has_tainted_flag = has_tainted(layout.state_dir, req.session_id)

    decision = evaluate_policy(
        req,
        layout,
        config,
        sid_valid=sid_valid,
        has_ack=has_ack_flag,
        has_notified=has_notified_flag,
        has_tainted=has_tainted_flag,
    )

    if sid_valid:
        if decision.mark_notified:
            ok = write_state_file(
                notified_path(layout.state_dir, req.session_id),
                harness,
                req.session_id,
            )
            if not ok:
                append_failure_log(
                    layout.state_dir,
                    harness,
                    event,
                    "io_error",
                    "Failed to write notified state file.",
                )
        if decision.mark_tainted:
            ok = write_state_file(
                tainted_path(layout.state_dir, req.session_id),
                harness,
                req.session_id,
            )
            if not ok:
                append_failure_log(
                    layout.state_dir,
                    harness,
                    event,
                    "io_error",
                    "Failed to write tainted state file.",
                )
        if decision.mark_ack:
            ok = write_state_file(
                ack_path(layout.state_dir, harness, req.session_id),
                harness,
                req.session_id,
            )
            if not ok:
                append_failure_log(
                    layout.state_dir,
                    harness,
                    event,
                    "io_error",
                    "Failed to write ack state file.",
                )
                if not decision.ack_best_effort:
                    return adapter.format_fallback_response(event)

    return adapter.format_response(event, decision)


def main(argv: list[str] | None = None, repo_root: Path | None = None) -> int:
    """CLI 진입점: argparse SystemExit 포함 모든 예외를 포착해 exit 0 fail-safe JSON을 출력."""
    args_list = list(sys.argv[1:] if argv is None else argv)
    resolved_root = (
        Path(__file__).resolve().parent.parent if repo_root is None else repo_root
    )
    fallback_hook, fallback_event = _best_effort_extract_cli(args_list)

    try:
        harness, event = _parse_strict_cli(args_list)
        fallback_hook, fallback_event = harness, event
        raw_stdin = sys.stdin.read()
        out = execute_guard(harness, event, raw_stdin, resolved_root)
        if out:
            sys.stdout.write(out + "\n")
        return 0
    except BaseException as exc:  # noqa: BLE001 — SystemExit 포함 전 예외 fail-safe 포착
        try:
            layout = resolve_repo_layout(resolved_root)
            append_failure_log(
                layout.state_dir,
                fallback_hook,
                fallback_event,
                "unexpected",
                f"{exc.__class__.__name__}: {exc}",
            )
        except BaseException:  # noqa: BLE001
            pass
        adapter = get_adapter(fallback_hook)
        fallback_out = adapter.format_fallback_response(fallback_event)
        if fallback_out:
            sys.stdout.write(fallback_out + "\n")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
