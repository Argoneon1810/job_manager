"""선언형 JSON(extractors.json) 기반 사용자 정의 외부 CLI 포맷 어댑터."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from .contracts import (
    MAX_EXTRACT_BYTES,
    STREAM_CHUNK_BYTES,
    ExtractResult,
    ToolStatus,
    collect_safe_artifacts,
    run_cli_subprocess,
)
from .user_config import CustomAdapterSpec

_PLACEHOLDER_RE = re.compile(r"\{(input|out_dir|mode|stem)\}")
_STDERR_SUMMARY_LIMIT = 300


def _safe_stem(input_path: Path) -> str:
    stem = input_path.stem
    if not stem or stem in (".", "..") or "/" in stem or "\\" in stem:
        return "input"
    return stem


def _render_args(
    args: tuple[str, ...],
    input_path: Path,
    out_dir: Path,
    mode: str,
) -> list[str]:
    mapping = {
        "input": str(input_path.resolve()),
        "out_dir": str(out_dir.resolve()),
        "mode": mode,
        "stem": _safe_stem(input_path),
    }
    return [_PLACEHOLDER_RE.sub(lambda m: mapping[m.group(1)], item) for item in args]


class CustomCliExtractor:
    """사용자 정의 외부 CLI를 기존 Extractor 프로토콜과 보안 경계 안에서 실행한다."""

    def __init__(self, spec: CustomAdapterSpec) -> None:
        self.spec = spec
        self.name = f"custom:{spec.id}"
        self.extensions = spec.extensions

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        del mode
        status = locator.find_custom(self.spec)
        return (status.available, [status])

    def inspect(
        self,
        input_path: Path,
        locator: Any,
        repo_root: Path | None = None,
    ) -> dict[str, Any]:
        del repo_root
        avail, statuses = self.check_available("auto", locator)
        st = statuses[0]
        install_hints = [f"{st.name}: {st.install_hint}"] if (not avail and st.install_hint) else []
        manual_alts = [st.manual_alternative] if (not avail and st.manual_alternative) else []
        return {
            "input_path": str(input_path),
            "supported": True,
            "format": input_path.suffix.lower(),
            "adapter": self.name,
            "available": avail,
            "missing_tools": [] if avail else [st.name],
            "install_hints": install_hints,
            "manual_alternatives": manual_alts,
            "file_size": input_path.stat().st_size,
            "warnings": [],
            "entries": [],
        }

    def extract(
        self,
        input_path: Path,
        out_dir: Path,
        mode: str,
        locator: Any,
        entries: list[str] | None = None,
        exts: set[str] | None = None,
        repo_root: Path | None = None,
    ) -> ExtractResult:
        del entries, exts, repo_root
        ext = input_path.suffix.lower()
        avail, statuses = self.check_available(mode, locator)
        st = statuses[0]
        if not avail or not st.path:
            return ExtractResult(
                status="missing_tool",
                input_path=str(input_path),
                format=ext,
                adapter=self.name,
                summary=f"사용자 정의 어댑터({self.name}) 실행 파일을 찾을 수 없습니다.",
                missing_tools=[st.name],
                install_hints=[f"{st.name}: {st.install_hint}"] if st.install_hint else [],
                manual_alternatives=[st.manual_alternative] if st.manual_alternative else [],
            )

        rendered_args = _render_args(self.spec.args, input_path, out_dir, mode)
        cmd = [st.path, *rendered_args]
        stdout_file = (out_dir / "content.txt") if self.spec.stdout_to_text else None
        max_stdout = MAX_EXTRACT_BYTES if stdout_file is not None else STREAM_CHUNK_BYTES

        try:
            proc = run_cli_subprocess(
                cmd,
                timeout=self.spec.timeout_seconds,
                cwd=out_dir,
                stdout_to_file=stdout_file,
                max_stdout_bytes=max_stdout,
                max_stderr_bytes=STREAM_CHUNK_BYTES,
            )
        except subprocess.TimeoutExpired:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=self.name,
                tool_path=st.path,
                out_dir=str(out_dir),
                summary=f"사용자 어댑터({self.name}) 실행이 타임아웃({self.spec.timeout_seconds}초)으로 중단되었습니다.",
            )

        if proc.returncode != 0:
            err_tail = (proc.stderr or "").strip()
            if len(err_tail) > _STDERR_SUMMARY_LIMIT:
                err_tail = err_tail[:_STDERR_SUMMARY_LIMIT] + "..."
            detail = f" — {err_tail}" if err_tail else ""
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=self.name,
                tool_path=st.path,
                out_dir=str(out_dir),
                summary=f"사용자 어댑터({self.name})가 종료 코드 {proc.returncode}로 실패했습니다{detail}",
            )

        artifacts = collect_safe_artifacts(
            out_dir,
            outputs=list(self.spec.outputs),
            stdout_file=stdout_file,
        )
        if not artifacts:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=self.name,
                tool_path=st.path,
                out_dir=str(out_dir),
                summary=f"사용자 어댑터({self.name})가 유효한 산출물을 생성하지 않았습니다.",
            )

        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=ext,
            adapter=self.name,
            tool_path=st.path,
            out_dir=str(out_dir),
            artifacts=artifacts,
            summary=f"사용자 어댑터({self.name})로 산출물 {len(artifacts)}건을 추출했습니다.",
        )
