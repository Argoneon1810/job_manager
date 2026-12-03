"""선택 외부 CLI 어댑터: wordcraft-cli / LibreOffice soffice (.doc → 텍스트·PDF)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from .contracts import (
    ExtractResult,
    ToolStatus,
    run_cli_subprocess,
)


def _missing_doc_result(input_path: Path, statuses: list[ToolStatus]) -> ExtractResult:
    return ExtractResult(
        status="missing_tool",
        input_path=str(input_path),
        format=".doc",
        adapter="cli_legacy_doc",
        summary="구형 .doc 처리용 외부 CLI(wordcraft-cli 또는 LibreOffice soffice)가 설치되어 있지 않습니다.",
        missing_tools=[s.name for s in statuses],
        install_hints=[f"{s.name}: {s.install_hint}" for s in statuses],
        manual_alternatives=sorted({s.manual_alternative for s in statuses}),
    )


class CliLegacyDocExtractor:
    name = "cli_legacy_doc"
    extensions = (".doc",)

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        statuses = [locator.find("wordcraft-cli"), locator.find("soffice")]
        if any(s.available for s in statuses):
            return True, statuses
        return False, statuses

    def inspect(self, input_path: Path, locator: Any, repo_root: Path | None = None) -> dict[str, Any]:
        avail, statuses = self.check_available("auto", locator)
        return {
            "input_path": str(input_path),
            "format": ".doc",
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
            return _missing_doc_result(input_path, statuses)

        installed = [s for s in statuses if s.available and s.path]
        prior_warnings: list[str] = []
        last_error: ExtractResult | None = None

        for idx, tool in enumerate(installed):
            res = (
                self._run_wordcraft(tool, input_path, out_dir, mode)
                if tool.name == "wordcraft-cli"
                else self._run_soffice(tool, input_path, out_dir, mode)
            )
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

    def _run_wordcraft(
        self,
        tool: ToolStatus,
        input_path: Path,
        out_dir: Path,
        mode: str,
    ) -> ExtractResult:
        assert tool.path is not None
        want_text = mode in ("auto", "text", "both")
        want_pdf = mode in ("visual", "both")
        artifacts: list[dict[str, str]] = []
        warnings: list[str] = []
        text_len = 0

        if want_text:
            cmd = [tool.path, "text", str(input_path)]
            try:
                proc = run_cli_subprocess(cmd)
            except subprocess.TimeoutExpired:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".doc",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary="wordcraft-cli 텍스트 추출 타임아웃(60초 초과)",
                    manual_alternatives=[tool.manual_alternative],
                )
            if proc.returncode != 0:
                stderr = (proc.stderr or proc.stdout or "").strip()[:300]
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".doc",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"wordcraft-cli 텍스트 추출 실패(코드 {proc.returncode}): {stderr}",
                    manual_alternatives=[tool.manual_alternative],
                )
            text = (proc.stdout or "").strip()
            text_file = out_dir / "content.txt"
            text_file.write_text(text + ("\n" if text else ""), encoding="utf-8", newline="\n")
            artifacts.append({"kind": "text", "path": str(text_file)})
            text_len = len(text)

        if want_pdf:
            pdf_file = out_dir / "rendered.pdf"
            cmd = [tool.path, "convert", str(input_path), str(pdf_file)]
            pdf_err: str | None = None
            try:
                proc = run_cli_subprocess(cmd)
                if proc.returncode != 0:
                    stderr = (proc.stderr or proc.stdout or "").strip()[:300]
                    pdf_err = f"wordcraft-cli PDF 변환 실패(코드 {proc.returncode}): {stderr}"
                elif not pdf_file.is_file():
                    pdf_err = "wordcraft-cli가 종료 코드 0을 반환했으나 rendered.pdf가 생성되지 않았습니다."
            except subprocess.TimeoutExpired:
                pdf_err = "wordcraft-cli PDF 변환 타임아웃(60초 초과)"

            if pdf_err:
                if want_text and artifacts:
                    warnings.append(f"PDF 미생성(텍스트는 보존됨): {pdf_err}")
                else:
                    return ExtractResult(
                        status="error",
                        input_path=str(input_path),
                        format=".doc",
                        adapter=f"{self.name}:{tool.name}",
                        tool_path=tool.path,
                        summary=pdf_err,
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
            format=".doc",
            adapter=f"{self.name}:{tool.name}",
            tool_path=tool.path,
            out_dir=str(out_dir),
            artifacts=artifacts,
            summary=", ".join(summary_parts) + " 완료",
            warnings=warnings,
        )

    def _run_soffice(
        self,
        tool: ToolStatus,
        input_path: Path,
        out_dir: Path,
        mode: str,
    ) -> ExtractResult:
        assert tool.path is not None
        warnings: list[str] = []
        if mode == "text":
            warnings.append(".doc 포맷은 soffice에서 PDF 변환만 지원해 PDF로 변환했습니다.")

        staged_dir = out_dir / "_input"
        staged_dir.mkdir(parents=True, exist_ok=True)
        staged_input = staged_dir / input_path.name
        shutil.copy2(input_path, staged_input)

        profile_dir = out_dir / "lo_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        profile_uri = profile_dir.resolve().as_uri()
        cmd = [
            tool.path,
            f"-env:UserInstallation={profile_uri}",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out_dir),
            str(staged_input),
        ]
        try:
            proc = run_cli_subprocess(cmd)
        except subprocess.TimeoutExpired:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=".doc",
                adapter=f"{self.name}:{tool.name}",
                tool_path=tool.path,
                summary="soffice PDF 변환 타임아웃(60초 초과)",
                manual_alternatives=[tool.manual_alternative],
            )
        if proc.returncode != 0:
            stderr = (proc.stderr or proc.stdout or "").strip()[:300]
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=".doc",
                adapter=f"{self.name}:{tool.name}",
                tool_path=tool.path,
                summary=f"soffice PDF 변환 실패(코드 {proc.returncode}): {stderr}",
                manual_alternatives=[tool.manual_alternative],
            )

        expected_pdf = out_dir / f"{input_path.stem}.pdf"
        if not expected_pdf.is_file():
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=".doc",
                adapter=f"{self.name}:{tool.name}",
                tool_path=tool.path,
                summary=f"soffice가 종료 코드 0을 반환했으나 예상 PDF({expected_pdf.name})가 생성되지 않았습니다.",
                manual_alternatives=[tool.manual_alternative],
            )

        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=".doc",
            adapter=f"{self.name}:{tool.name}",
            tool_path=tool.path,
            out_dir=str(out_dir),
            artifacts=[{"kind": "pdf", "path": str(expected_pdf)}],
            summary=f"PDF 변환 완료 ({expected_pdf.name})",
            warnings=warnings,
        )
