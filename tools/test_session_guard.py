"""tools/session_guard.py 및 tools/guards/ 전수 단위·통합 테스트 (표준 라이브러리 전용)."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest import mock

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import session_guard as sg  # noqa: E402
from guards import (  # noqa: E402
    EVENT_PRE_TOOL,
    EVENT_PROMPT,
    EVENT_SESSION_START,
    HARNESS_ANTIGRAVITY,
    HARNESS_CLAUDE,
    RISK_CONFIG_FILENAME,
    TIER1_BLOCK_MESSAGE,
    TIER2_BLOCK_MESSAGE,
    TIER2_BRANCH_BLOCK_MESSAGE,
    UNACKED_TOOL_BLOCK_MESSAGE,
    ack_path,
    append_failure_log,
    cleanup_expired_states,
    failure_log_path,
    has_tainted,
    has_valid_state_file,
    load_risk_config,
    notified_path,
    parse_core_hooks_path,
    resolve_repo_layout,
    tainted_path,
    write_state_file,
)


def _init_fake_git_repo(
    root: Path,
    *,
    branch: str = "main",
    hooks_path: str | None = ".githooks",
    detached: bool = False,
) -> Path:
    git_dir = root / ".git"
    git_dir.mkdir(parents=True, exist_ok=True)
    if detached:
        (git_dir / "HEAD").write_text("deadbeef" * 5 + "\n", encoding="utf-8")
    else:
        (git_dir / "HEAD").write_text(f"ref: refs/heads/{branch}\n", encoding="utf-8")
    cfg_lines = [
        "[core]",
        "\trepositoryformatversion = 0",
        "\tfilemode = false",
    ]
    if hooks_path is not None:
        cfg_lines.append(f"\thooksPath = {hooks_path}")
    cfg_lines.extend(
        [
            '[remote "origin"]',
            "\turl = https://example.com/repo.git",
            "\tfetch = +refs/heads/*:refs/remotes/origin/*",
            "\tfetch = +refs/tags/*:refs/tags/*",
        ]
    )
    (git_dir / "config").write_text("\n".join(cfg_lines) + "\n", encoding="utf-8")
    return git_dir


def _init_linked_worktree(
    main_repo: Path,
    wt_root: Path,
    *,
    wt_name: str = "wt-peer",
    branch: str = "personal/test",
) -> Path:
    wt_root.mkdir(parents=True, exist_ok=True)
    wt_git_meta = main_repo / ".git" / "worktrees" / wt_name
    wt_git_meta.mkdir(parents=True, exist_ok=True)
    (wt_root / ".git").write_text(f"gitdir: {wt_git_meta}\n", encoding="utf-8")
    (wt_git_meta / "commondir").write_text("../..\n", encoding="utf-8")
    (wt_git_meta / "gitdir").write_text(f"{wt_root / '.git'}\n", encoding="utf-8")
    (wt_git_meta / "HEAD").write_text(f"ref: refs/heads/{branch}\n", encoding="utf-8")
    return wt_git_meta


class TestRiskConfig(unittest.TestCase):
    def test_missing_file_defaults_false_without_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = load_risk_config(Path(tmp))
            self.assertFalse(cfg.disable_session_privacy_gate)
            self.assertFalse(cfg.allow_agent_hook_edit)
            self.assertEqual(cfg.warnings, ())
            self.assertFalse(cfg.has_error)

    def test_partial_keys_allowed_without_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / RISK_CONFIG_FILENAME).write_text(
                json.dumps({"schema_version": 1, "disable_session_privacy_gate": True}),
                encoding="utf-8",
            )
            cfg = load_risk_config(root)
            self.assertTrue(cfg.disable_session_privacy_gate)
            self.assertFalse(cfg.allow_agent_hook_edit)
            self.assertEqual(cfg.warnings, ())
            self.assertFalse(cfg.has_error)

    def test_invalid_json_or_schema_falls_back_all_false(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / RISK_CONFIG_FILENAME).write_text("{broken", encoding="utf-8")
            cfg = load_risk_config(root)
            self.assertFalse(cfg.disable_session_privacy_gate)
            self.assertFalse(cfg.allow_agent_hook_edit)
            self.assertTrue(cfg.has_error)
            self.assertTrue(cfg.warnings)

            (root / RISK_CONFIG_FILENAME).write_text(
                json.dumps({"schema_version": 2, "disable_session_privacy_gate": True}),
                encoding="utf-8",
            )
            cfg2 = load_risk_config(root)
            self.assertFalse(cfg2.disable_session_privacy_gate)
            self.assertTrue(cfg2.has_error)

    def test_per_toggle_type_error_preserves_valid_sibling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / RISK_CONFIG_FILENAME).write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "disable_session_privacy_gate": "true",
                        "allow_agent_hook_edit": True,
                        "allow_hook_edit": True,
                    }
                ),
                encoding="utf-8",
            )
            cfg = load_risk_config(root)
            self.assertFalse(cfg.disable_session_privacy_gate)
            self.assertTrue(cfg.allow_agent_hook_edit)
            self.assertTrue(cfg.has_error)
            self.assertTrue(any("알 수 없는 키" in w for w in cfg.warnings))


class TestClaudeTwoTurnGate(unittest.TestCase):
    def test_session_start_banner_and_two_turn_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_fake_git_repo(root)

            # SessionStart: systemMessage + additionalContext 동시 출력
            start_out = sg.execute_guard(HARNESS_CLAUDE, EVENT_SESSION_START, "{}", root)
            assert start_out is not None
            start_data = json.loads(start_out)
            self.assertIn("세션 시작 개인정보 보호 가드", start_data["systemMessage"])
            self.assertEqual(
                start_data["systemMessage"],
                start_data["hookSpecificOutput"]["additionalContext"],
            )

            # 1턴: 차단 + notified 생성
            p1 = json.dumps({"session_id": "sess-1", "prompt": "이력서 읽어 줘"})
            out1 = sg.execute_guard(HARNESS_CLAUDE, EVENT_PROMPT, p1, root)
            assert out1 is not None
            d1 = json.loads(out1)
            self.assertEqual(d1["decision"], "block")
            self.assertIn("LLM 프로바이더 전송", d1["reason"])

            # 2턴 취소어·공백: 차단 유지
            for cancel_input in ("취소", "cancel", "  STOP! ", "   "):
                pc = json.dumps({"session_id": "sess-1", "prompt": cancel_input})
                outc = sg.execute_guard(HARNESS_CLAUDE, EVENT_PROMPT, pc, root)
                assert outc is not None
                self.assertEqual(json.loads(outc)["decision"], "block")

            # 2턴 비취소 새 메시지: 해제(ack) + 빈 출력
            p2 = json.dumps({"session_id": "sess-1", "prompt": "확인했습니다. 작업 진행"})
            out2 = sg.execute_guard(HARNESS_CLAUDE, EVENT_PROMPT, p2, root)
            self.assertIsNone(out2)

            # 3턴: 통과
            p3 = json.dumps({"session_id": "sess-1", "prompt": "다음 질문"})
            self.assertIsNone(sg.execute_guard(HARNESS_CLAUDE, EVENT_PROMPT, p3, root))

            # 다른 session_id는 다시 1턴 차단
            p_other = json.dumps({"session_id": "sess-2", "prompt": "새 세션"})
            out_other = sg.execute_guard(HARNESS_CLAUDE, EVENT_PROMPT, p_other, root)
            assert out_other is not None
            self.assertEqual(json.loads(out_other)["decision"], "block")


class TestAntigravityResidualGate(unittest.TestCase):
    def test_pure_ack_passes_first_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_fake_git_repo(root)

            start_out = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_SESSION_START, "{}", root)
            assert start_out is not None
            sdata = json.loads(start_out)
            md = sdata["injectSteps"][0]["systemMessage"]["metadata"]["user_markdown"]
            self.assertEqual(sdata["injectSteps"][0]["systemMessage"]["systemMessage"], "")
            self.assertIn("확인", md)
            self.assertNotIn(".githooks가 비활성", md)

            for idx, word in enumerate(("확인", "확인했습니다.", "동의", "ack", "OK!")):
                sid = f"ag-ok-{idx}"
                payload = json.dumps({"rootConversationId": sid, "lastUserInput": word})
                out = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, payload, root)
                assert out is not None
                res = json.loads(out)
                self.assertEqual(res["terminationBehavior"], "")

    def test_non_ack_or_path_or_newline_seals_permanently(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_fake_git_repo(root)
            layout = resolve_repo_layout(root)

            for idx, bad_input in enumerate(
                ("이력서 봐 줘", "확인\n다음 줄", "확인/파일", "확인 \\경로")
            ):
                sid = f"ag-taint-{idx}"
                p1 = json.dumps({"rootConversationId": sid, "lastUserInput": bad_input})
                out1 = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, p1, root)
                assert out1 is not None
                self.assertEqual(json.loads(out1)["terminationBehavior"], "terminate")
                self.assertTrue(has_tainted(layout.state_dir, sid))

                # 2턴에 순수 "확인"을 보내도 영구 봉인 유지
                p2 = json.dumps({"rootConversationId": sid, "lastUserInput": "확인"})
                out2 = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, p2, root)
                assert out2 is not None
                self.assertEqual(json.loads(out2)["terminationBehavior"], "terminate")
                self.assertIn("봉인", json.loads(out2)["injectSteps"][0]["errorMessage"]["userMessage"])


class TestPreToolUseAndRiskToggle(unittest.TestCase):
    def test_unacked_tool_denied_without_state_pollution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_fake_git_repo(root)
            layout = resolve_repo_layout(root)

            payload = json.dumps(
                {"session_id": "s-tool", "tool_name": "Read", "tool_input": {"file_path": "README.md"}}
            )
            out = sg.execute_guard(HARNESS_CLAUDE, EVENT_PRE_TOOL, payload, root)
            assert out is not None
            res = json.loads(out)
            self.assertEqual(res["hookSpecificOutput"]["permissionDecision"], "deny")
            self.assertEqual(
                res["hookSpecificOutput"]["permissionDecisionReason"],
                UNACKED_TOOL_BLOCK_MESSAGE,
            )
            # notified / tainted 생성 금지(상태 미오염)
            self.assertFalse(notified_path(layout.state_dir, "s-tool").exists())
            self.assertFalse(tainted_path(layout.state_dir, "s-tool").exists())

    def test_disable_gate_allows_normal_tool_and_best_effort_ack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_fake_git_repo(root)
            layout = resolve_repo_layout(root)
            (root / RISK_CONFIG_FILENAME).write_text(
                json.dumps({"schema_version": 1, "disable_session_privacy_gate": True}),
                encoding="utf-8",
            )

            # 비보호 도구 즉시 허용(Antigravity는 명시적 allow JSON)
            tp = json.dumps(
                {
                    "rootConversationId": "ag-dis",
                    "toolCall": {"name": "read_file", "args": {"Path": str(root / "README.md")}},
                }
            )
            tout = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PRE_TOOL, tp, root)
            assert tout is not None
            self.assertEqual(json.loads(tout), {"decision": "allow"})

            # 부모 프롬프트 통과 시 ack 미존재면 기록, 이미 존재하면 덮어쓰기 생략
            pp = json.dumps({"rootConversationId": "ag-dis", "lastUserInput": "바로 시작"})
            pout = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, pp, root)
            assert pout is not None
            self.assertEqual(json.loads(pout)["terminationBehavior"], "")
            ack_f = ack_path(layout.state_dir, HARNESS_ANTIGRAVITY, "ag-dis")
            self.assertTrue(has_valid_state_file(ack_f, HARNESS_ANTIGRAVITY, "ag-dis"))

            with mock.patch.object(sg, "write_state_file") as mocked_write:
                pout2 = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, pp, root)
                assert pout2 is not None
                self.assertEqual(json.loads(pout2)["terminationBehavior"], "")
                mocked_write.assert_not_called()

            # ack 쓰기 실패 시에도 로그만 남기고 부모 허용(best-effort)
            pp_fail = json.dumps({"rootConversationId": "ag-dis-io", "lastUserInput": "시작"})
            with mock.patch.object(sg, "write_state_file", return_value=False):
                pout3 = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, pp_fail, root)
                assert pout3 is not None
                self.assertEqual(json.loads(pout3)["terminationBehavior"], "")
            self.assertTrue(failure_log_path(layout.state_dir).exists())


class TestPathAndShellProtection(unittest.TestCase):
    def _setup_acked_repo(
        self,
        tmp: str,
        *,
        branch: str = "main",
        allow_edit: bool = False,
        detached: bool = False,
        is_git: bool = True,
    ) -> tuple[Path, Path]:
        root = Path(tmp) / "main-wt"
        root.mkdir(parents=True, exist_ok=True)
        if is_git:
            _init_fake_git_repo(root, branch=branch, detached=detached)
        if allow_edit:
            (root / RISK_CONFIG_FILENAME).write_text(
                json.dumps({"schema_version": 1, "allow_agent_hook_edit": True}),
                encoding="utf-8",
            )
        layout = resolve_repo_layout(root)
        write_state_file(ack_path(layout.state_dir, HARNESS_CLAUDE, "s1"), HARNESS_CLAUDE, "s1")
        return root, layout.state_dir

    def _run_claude_tool(self, root: Path, tool_name: str, tool_input: dict[str, object]) -> dict[str, object] | None:
        payload = json.dumps(
            {
                "session_id": "s1",
                "cwd": str(root),
                "tool_name": tool_name,
                "tool_input": tool_input,
            }
        )
        out = sg.execute_guard(HARNESS_CLAUDE, EVENT_PRE_TOOL, payload, root)
        return json.loads(out) if out else None

    def test_tier1_read_allowed_write_and_shell_controlled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, state_dir = self._setup_acked_repo(tmp, allow_edit=True)

            # 전용 읽기 도구는 .job-manager.risk.json 및 guard-failures.log 허용
            self.assertIsNone(
                self._run_claude_tool(root, "Read", {"file_path": str(root / RISK_CONFIG_FILENAME)})
            )
            self.assertIsNone(
                self._run_claude_tool(root, "read_file", {"Path": str(state_dir / "guard-failures.log")})
            )

            # 위치 불문 쓰기·NotebookEdit·미등록 도구 경로 인자 차단(allow_agent_hook_edit=True여도 영구 차단)
            for tool, args in (
                ("Write", {"file_path": str(root / RISK_CONFIG_FILENAME)}),
                ("NotebookEdit", {"notebook_path": str(root / RISK_CONFIG_FILENAME)}),
                ("CustomMcpTool", {"target": str(Path(tmp) / "other" / RISK_CONFIG_FILENAME)}),
                ("edit_file", {"Path": str(state_dir / "ack-claude-s1.json")}),
            ):
                res = self._run_claude_tool(root, tool, args)
                assert res is not None
                self.assertEqual(res["hookSpecificOutput"]["permissionDecisionReason"], TIER1_BLOCK_MESSAGE)

            # git clean 삭제 차단 vs 드라이런 허용
            res_clean = self._run_claude_tool(root, "Bash", {"command": "git clean -fdx"})
            assert res_clean is not None
            self.assertEqual(res_clean["hookSpecificOutput"]["permissionDecisionReason"], TIER1_BLOCK_MESSAGE)
            self.assertIsNone(self._run_claude_tool(root, "Bash", {"command": "git clean -nd"}))

            # 등급 1 셸 화이트리스트 허용
            for ok_cmd in (
                "git status .job-manager.risk.json",
                "git check-ignore .job-manager.risk.json",
                "git log -n 5 -- .job-manager.risk.json",
                "git show HEAD:.gitignore",
                "git grep .job-manager.risk.json",
                "rg .job-manager.risk.json",
                "cd D:\\repo && git check-ignore .job-manager.risk.json",
                "Set-Location D:\\repo; git status",
                "python -X utf8 .claude/skills/commit-changes/scripts/check_commit_msg.py --file .git/msg/m.txt",
                'git commit -m "docs: mention .job-manager.risk.json"',
            ):
                self.assertIsNone(
                    self._run_claude_tool(root, "Bash", {"command": ok_cmd}),
                    msg=f"Should allow: {ok_cmd}",
                )

            # 등급 1 셸 화이트리스트 차단
            for bad_cmd in (
                'git commit -m "$(cat .job-manager.risk.json)"',
                'git commit -m "`cat .job-manager.risk.json`"',
                "git status\nrm .job-manager.risk.json",
                "git log --output=.job-manager.risk.json",
                "git commit -F .job-manager.risk.json",
                "git status; rm .job-manager.risk.json",
                "cat .job-manager.risk.json",
                "Get-Content .job-manager.risk.json",
                "git add -f .job-manager.risk.json",
                "python -c \"open('.job-manager.risk.json','w')\"",
            ):
                res = self._run_claude_tool(root, "run_command", {"CommandLine": bad_cmd})
                assert res is not None, f"Should deny: {bad_cmd}"
                self.assertEqual(res["hookSpecificOutput"]["permissionDecisionReason"], TIER1_BLOCK_MESSAGE)

    def test_tier2_branch_gating_sibling_worktree_and_shell_patterns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root, _ = self._setup_acked_repo(tmp, branch="main", allow_edit=False)
            peer = Path(tmp) / "peer-wt"
            _init_linked_worktree(root, peer, branch="personal/me")

            # 기본 차단(allow_agent_hook_edit=False): 현재·형제 worktree·.git/config·settings.local.json
            for target in (
                root / ".claude" / "settings.local.json",
                root / ".git" / "config",
                peer / ".githooks" / "lib.sh",
                peer / "tools" / "guards" / "policy.py",
            ):
                res = self._run_claude_tool(root, "edit_file", {"Path": str(target)})
                assert res is not None
                self.assertEqual(res["hookSpecificOutput"]["permissionDecisionReason"], TIER2_BLOCK_MESSAGE)

            # 등급 2 셸 허용 vs 차단
            for ok_cmd in (
                "git config core.hooksPath .githooks",
                "git config --get core.hooksPath",
                "git diff .githooks/lib.sh > diff.patch",
                "python -X utf8 tools/test_session_guard.py",
                "git status; git log -n 1 -- .githooks/lib.sh",
            ):
                self.assertIsNone(
                    self._run_claude_tool(root, "PowerShell", {"CommandLine": ok_cmd}),
                    msg=f"Should allow Tier2 safe cmd: {ok_cmd}",
                )

            for bad_cmd in (
                "git config --unset core.hooksPath",
                "git config core.hooksPath /tmp/evil",
                "py -c \"open('.githooks/lib.sh','w')\"",
                "python -X utf8 -c \"open('tools/session_guard.py','w')\"",
                "pwsh -NoProfile -Command \"Set-Content .agents/hooks.json '{}'\"",
                "echo {} > .claude/settings.json",
                "rm .githooks/pre-commit",
                "git checkout -- .githooks/lib.sh",
            ):
                res = self._run_claude_tool(root, "PowerShell", {"CommandLine": bad_cmd})
                assert res is not None, f"Should deny Tier2 cmd: {bad_cmd}"
                self.assertEqual(res["hookSpecificOutput"]["permissionDecisionReason"], TIER2_BLOCK_MESSAGE)

        # allow_agent_hook_edit=True: main 허용, personal/*·detached·비-git 전용 거부 문구
        with tempfile.TemporaryDirectory() as tmp:
            root_main, _ = self._setup_acked_repo(tmp, branch="main", allow_edit=True)
            self.assertIsNone(
                self._run_claude_tool(root_main, "edit_file", {"Path": str(root_main / ".githooks" / "lib.sh")})
            )

        for label, kw in (
            ("personal", {"branch": "personal/argoneon", "allow_edit": True}),
            ("detached", {"detached": True, "allow_edit": True}),
            ("non-git", {"is_git": False, "allow_edit": True}),
        ):
            with tempfile.TemporaryDirectory() as tmp:
                r, _ = self._setup_acked_repo(tmp, **kw)
                res = self._run_claude_tool(r, "edit_file", {"Path": str(r / ".githooks" / "lib.sh")})
                assert res is not None, f"Should deny for {label}"
                self.assertEqual(
                    res["hookSpecificOutput"]["permissionDecisionReason"],
                    TIER2_BRANCH_BLOCK_MESSAGE,
                )


class TestStateLifetimeWorktreeAndHooksWarning(unittest.TestCase):
    def test_tainted_corrupt_persists_and_cleanup_lifetimes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_fake_git_repo(root)
            layout = resolve_repo_layout(root)
            layout.state_dir.mkdir(parents=True, exist_ok=True)

            # 0바이트 tainted 파일 + 30일 전 mtime -> 존재만으로 봉인 + 자동 삭제 제외
            tf = tainted_path(layout.state_dir, "old-taint")
            tf.write_bytes(b"")
            old_30d = time.time() - 30 * 86400
            os.utime(tf, (old_30d, old_30d))

            # 10일 지난 notified -> 삭제 대상
            nf = notified_path(layout.state_dir, "old-noti")
            write_state_file(nf, HARNESS_CLAUDE, "old-noti")
            old_10d = time.time() - 10 * 86400
            os.utime(nf, (old_10d, old_10d))

            # 30일 된 ack -> 보존(90일 미만), 100일 된 ack -> 삭제
            af_keep = ack_path(layout.state_dir, HARNESS_ANTIGRAVITY, "keep-ack")
            write_state_file(af_keep, HARNESS_ANTIGRAVITY, "keep-ack")
            os.utime(af_keep, (old_30d, old_30d))

            af_drop = ack_path(layout.state_dir, HARNESS_ANTIGRAVITY, "drop-ack")
            write_state_file(af_drop, HARNESS_ANTIGRAVITY, "drop-ack")
            old_100d = time.time() - 100 * 86400
            os.utime(af_drop, (old_100d, old_100d))

            cleanup_expired_states(layout.state_dir, force=True)

            self.assertTrue(tf.exists())
            self.assertTrue(has_tainted(layout.state_dir, "old-taint"))
            self.assertFalse(nf.exists())
            self.assertTrue(af_keep.exists())
            self.assertFalse(af_drop.exists())

    def test_worktree_ack_inheritance_and_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main_wt = Path(tmp) / "main"
            child_wt = Path(tmp) / "child"
            main_wt.mkdir()
            _init_fake_git_repo(main_wt, branch="main")
            _init_linked_worktree(main_wt, child_wt, branch="feat/sub")

            # 부모에서 Antigravity 1턴 확인 -> child worktree 하위 세션이 rootConversationId로 상속
            p_parent = json.dumps({"rootConversationId": "parent-99", "lastUserInput": "확인"})
            out_p = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, p_parent, main_wt)
            assert out_p is not None
            self.assertEqual(json.loads(out_p)["terminationBehavior"], "")

            p_child = json.dumps(
                {
                    "rootConversationId": "parent-99",
                    "conversationId": "sub-1",
                    "lastUserInput": "하위 작업 수행",
                }
            )
            out_c = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, p_child, child_wt)
            assert out_c is not None
            self.assertEqual(json.loads(out_c)["terminationBehavior"], "")

            # 다른 독립 세션은 child worktree에서도 차단(격리)
            p_other = json.dumps({"rootConversationId": "indep-2", "lastUserInput": "독립 작업"})
            out_o = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, p_other, child_wt)
            assert out_o is not None
            self.assertEqual(json.loads(out_o)["terminationBehavior"], "terminate")

            # rootConversationId 누락 시 conversationId 폴백 + 로그 기록
            p_missing = json.dumps({"conversationId": "only-cid", "lastUserInput": "확인"})
            sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_PROMPT, p_missing, child_wt)
            log_text = failure_log_path(resolve_repo_layout(main_wt).state_dir).read_text(encoding="utf-8")
            self.assertIn("missing_root_cid", log_text)

    def test_antigravity_hooks_path_warning_and_log_rotation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            root.mkdir()
            _init_fake_git_repo(root, hooks_path=None)

            # 중복 fetch 키가 있는 config 파싱 확인
            parsed = parse_core_hooks_path((root / ".git" / "config").read_text(encoding="utf-8"))
            self.assertIsNone(parsed)

            # Antigravity SessionStart 경고 표시 vs Claude Code 미표시
            ag_out = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_SESSION_START, "{}", root)
            assert ag_out is not None
            self.assertIn(".githooks가 비활성", ag_out)

            cl_out = sg.execute_guard(HARNESS_CLAUDE, EVENT_SESSION_START, "{}", root)
            assert cl_out is not None
            self.assertNotIn(".githooks가 비활성", cl_out)

            # 비-git 복사본은 Antigravity도 .githooks 경고 제외
            nongit = Path(tmp) / "nongit"
            nongit.mkdir()
            ng_out = sg.execute_guard(HARNESS_ANTIGRAVITY, EVENT_SESSION_START, "{}", nongit)
            assert ng_out is not None
            self.assertNotIn(".githooks가 비활성", ng_out)

            # 로그 100KB 회전 확인
            state_dir = resolve_repo_layout(root).state_dir
            lf = failure_log_path(state_dir)
            state_dir.mkdir(parents=True, exist_ok=True)
            lf.write_text(("x" * 100 + "\n") * 1100, encoding="utf-8")
            append_failure_log(state_dir, HARNESS_CLAUDE, EVENT_PROMPT, "unexpected", "trigger rotate")
            self.assertLess(lf.stat().st_size, 100 * 1024)


class TestCliSmokeAndTiming(unittest.TestCase):
    def test_isolated_cli_fallbacks_and_timing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            iso = Path(tmp) / "iso-repo"
            iso_tools = iso / "tools"
            iso_tools.mkdir(parents=True)
            _init_fake_git_repo(iso, branch="main")
            shutil.copy2(_TOOLS_DIR / "session_guard.py", iso_tools / "session_guard.py")
            shutil.copytree(_TOOLS_DIR / "guards", iso_tools / "guards")
            script = iso_tools / "session_guard.py"

            # 깨진 stdin JSON: 3개 이벤트 모두 exit 0 + 유효 JSON 폴백
            for hook, event, expected_key in (
                (HARNESS_CLAUDE, EVENT_SESSION_START, "systemMessage"),
                (HARNESS_CLAUDE, EVENT_PROMPT, "decision"),
                (HARNESS_CLAUDE, EVENT_PRE_TOOL, "hookSpecificOutput"),
                (HARNESS_ANTIGRAVITY, EVENT_SESSION_START, "injectSteps"),
                (HARNESS_ANTIGRAVITY, EVENT_PROMPT, "terminationBehavior"),
                (HARNESS_ANTIGRAVITY, EVENT_PRE_TOOL, "decision"),
            ):
                proc = subprocess.run(
                    [sys.executable, "-X", "utf8", str(script), "--hook", hook, "--event", event],
                    input="{broken-json",
                    text=True,
                    capture_output=True,
                    encoding="utf-8",
                    check=False,
                )
                self.assertEqual(proc.returncode, 0, msg=proc.stderr)
                parsed = json.loads(proc.stdout)
                self.assertIn(expected_key, parsed)

            # 잘못된 CLI 인자(미확정): 기본 claude pre-tool deny + exit 0
            proc_bad = subprocess.run(
                [sys.executable, "-X", "utf8", str(script), "--unknown-flag"],
                input="{}",
                text=True,
                capture_output=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc_bad.returncode, 0)
            bad_json = json.loads(proc_bad.stdout)
            self.assertEqual(bad_json["hookSpecificOutput"]["permissionDecision"], "deny")

            # 내부 로직 50ms 이내 확인
            layout = resolve_repo_layout(iso)
            write_state_file(ack_path(layout.state_dir, HARNESS_CLAUDE, "perf-1"), HARNESS_CLAUDE, "perf-1")
            payload = json.dumps(
                {"session_id": "perf-1", "tool_name": "Read", "tool_input": {"file_path": "README.md"}}
            )
            t0 = time.perf_counter()
            sg.execute_guard(HARNESS_CLAUDE, EVENT_PRE_TOOL, payload, iso)
            elapsed_ms = (time.perf_counter() - t0) * 1000
            self.assertLess(elapsed_ms, 50.0, msg=f"Internal guard logic too slow: {elapsed_ms:.1f}ms")

            # CLI 왕복 200ms 이내 확인 (워밍업 1회 후 실측)
            cmd = [sys.executable, "-X", "utf8", str(script), "--hook", "claude", "--event", "pre-tool"]
            subprocess.run(cmd, input=payload, text=True, capture_output=True, encoding="utf-8", check=False)
            t1 = time.perf_counter()
            p_fast = subprocess.run(cmd, input=payload, text=True, capture_output=True, encoding="utf-8", check=False)
            cli_ms = (time.perf_counter() - t1) * 1000
            self.assertEqual(p_fast.returncode, 0)
            self.assertLess(cli_ms, 200.0, msg=f"CLI roundtrip too slow: {cli_ms:.1f}ms")


if __name__ == "__main__":
    unittest.main(verbosity=2)
