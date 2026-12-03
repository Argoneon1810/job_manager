"""선택 외부 CLI 어댑터: rhwp / auto-hwp (.hwp, .hwpx)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from .contracts import (
    ExtractResult,
    ToolStatus,
    run_cli_subprocess,
)


def _missing_result(input_path: Path, statuses: list[ToolStatus]) -> ExtractResult:
    return ExtractResult(
        status="missing_tool",
        input_path=str(input_path),
        format=input_path.suffix.lower(),
        adapter="cli_hwp",
        summary="HWP 처리용 외부 CLI(rhwp 또는 auto-hwp)가 설치되어 있지 않습니다.",
        missing_tools=[s.name for s in statuses],
        install_hints=[f"{s.name}: {s.install_hint}" for s in statuses],
        manual_alternatives=sorted({s.manual_alternative for s in statuses}),
    )


def _parse_rhwp_text_json(raw: str) -> str:
    data = json.loads(raw)
    if isinstance(data, dict) and isinstance(data.get("pages"), list):
        pages = [str(p.get("text", "")) for p in data["pages"] if isinstance(p, dict)]
        return "\n\n".join(p.strip() for p in pages if p.strip())
    if isinstance(data, dict) and isinstance(data.get("text"), str):
        return data["text"].strip()
    raise ValueError("rhwp export-text --json 출력에 pages[].text 필드가 없습니다.")


class CliHwpExtractor:
    name = "cli_hwp"
    extensions = (".hwp", ".hwpx")

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        statuses = [locator.find("rhwp"), locator.find("auto-hwp")]
        if any(s.available for s in statuses):
            return True, statuses
        return False, statuses

    def inspect(self, input_path: Path, locator: Any, repo_root: Path | None = None) -> dict[str, Any]:
        avail, statuses = self.check_available("auto", locator)
        return {
            "input_path": str(input_path),
            "format": input_path.suffix.lower(),
            "supported": True,
            "adapter": self.name,
            "available": avail,
            "missing_tools": [] if avail else [s.name for s in statuses],
            "entries": [],
            "total_size": 0,
            "ext_summary": {},
            "warnings": [],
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
        avail, statuses = self.check_available(mode, locator)
        if not avail:
            return _missing_result(input_path, statuses)

        installed = [s for s in statuses if s.available and s.path]
        prior_warnings: list[str] = []
        last_error: ExtractResult | None = None

        for idx, tool in enumerate(installed):
            res = self._run_with_tool(tool, input_path, out_dir, mode)
            if res.status == "ok":
                res.warnings = prior_warnings + res.warnings
                return res
            last_error = res
            if idx + 1 < len(installed):
                next_tool = installed[idx + 1]
                prior_warnings.append(
                    f"{tool.name} 실행 실패로 {next_tool.name} 폴백을 시도했습니다: {res.summary}"
                )

        assert last_error is not None
        last_error.warnings = prior_warnings + last_error.warnings
        return last_error

    def _run_with_tool(
        self,
        tool: ToolStatus,
        input_path: Path,
        out_dir: Path,
        mode: str,
    ) -> ExtractResult:
        assert tool.path is not None
        ext = input_path.suffix.lower()
        want_text = mode in ("auto", "text", "both")
        want_pdf = mode in ("visual", "both")
        artifacts: list[dict[str, str]] = []
        warnings: list[str] = []
        text_len = 0

        if want_text:
            cmd = (
                [tool.path, "export-text", str(input_path), "--json"]
                if tool.name == "rhwp"
                else [tool.path, "extract-text", str(input_path)]
            )
            try:
                proc = run_cli_subprocess(cmd)
            except subprocess.TimeoutExpired:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=ext,
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"{tool.name} 텍스트 추출 타임아웃(60초 초과)",
                    manual_alternatives=[tool.manual_alternative],
                )
            if proc.returncode != 0:
                stderr = (proc.stderr or proc.stdout or "").strip()[:300]
                hint = (
                    " (auto-hwp에서 .hwp 지원은 --features rhwp 빌드가 필요합니다)"
                    if tool.name == "auto-hwp" and ext == ".hwp"
                    else ""
                )
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=ext,
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"{tool.name} 텍스트 추출 실패(코드 {proc.returncode}){hint}: {stderr}",
                    install_hints=[f"{tool.name}: {tool.install_hint}"],
                    manual_alternatives=[tool.manual_alternative],
                )
            try:
                text = _parse_rhwp_text_json(proc.stdout) if tool.name == "rhwp" else proc.stdout.strip()
            except (json.JSONDecodeError, ValueError) as exc:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=ext,
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"{tool.name} JSON 파싱 실패: {exc}",
                    manual_alternatives=[tool.manual_alternative],
                )
            text_file = out_dir / "content.txt"
            text_file.write_text(text + ("\n" if text else ""), encoding="utf-8", newline="\n")
            artifacts.append({"kind": "text", "path": str(text_file)})
            text_len = len(text)

        if want_pdf:
            pdf_file = out_dir / "rendered.pdf"
            cmd = (
                [tool.path, "export-pdf", str(input_path), "-o", str(pdf_file), "--json"]
                if tool.name == "rhwp"
                else [tool.path, "export-pdf", str(input_path), "-o", str(pdf_file)]
            )
            pdf_err: str | None = None
            try:
                proc = run_cli_subprocess(cmd)
                if proc.returncode != 0:
                    stderr = (proc.stderr or proc.stdout or "").strip()[:300]
                    pdf_err = f"{tool.name} PDF 변환 실패(코드 {proc.returncode}): {stderr}"
                elif not pdf_file.is_file():
                    pdf_err = f"{tool.name}가 종료 코드 0을 반환했으나 rendered.pdf가 생성되지 않았습니다."
            except subprocess.TimeoutExpired:
                pdf_err = f"{tool.name} PDF 변환 타임아웃(60초 초과)"

            if pdf_err:
                if want_text and artifacts:
                    warnings.append(f"PDF 미생성(텍스트는 보존됨): {pdf_err}")
                else:
                    return ExtractResult(
                        status="error",
                        input_path=str(input_path),
                        format=ext,
                        adapter=f"{self.name}:{tool.name}",
                        tool_path=tool.path,
                        summary=pdf_err,
                        install_hints=[f"{tool.name}: {tool.install_hint}"],
                        manual_alternatives=[tool.manual_alternative],
                    )
            else:
                artifacts.append({"kind": "pdf", "path": str(pdf_file)})

        summary_parts: list[str] = []
        if want_text:
            summary_parts.append(f"텍스트 {text_len}자")
        if any(a["kind"] == "pdf" for a in artifacts):
            summary_parts.append("PDF 생성")
        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=ext,
            adapter=f"{self.name}:{tool.name}",
            tool_path=tool.path,
            out_dir=str(out_dir),
            artifacts=artifacts,
            summary=", ".join(summary_parts) + " 완료",
            warnings=warnings,
        )
