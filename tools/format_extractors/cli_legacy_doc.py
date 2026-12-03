"""선택 외부 CLI 어댑터: LibreOffice soffice (.doc → 격리 프로필 PDF)."""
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


class CliLegacyDocExtractor:
    name = "cli_legacy_doc"
    extensions = (".doc",)

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        st = locator.find("soffice")
        return st.available, [st]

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
        tool = statuses[0]
        if not avail or not tool.path:
            return ExtractResult(
                status="missing_tool",
                input_path=str(input_path),
                format=".doc",
                adapter=self.name,
                summary="구형 .doc 변환용 LibreOffice(soffice)가 설치되어 있지 않습니다.",
                missing_tools=[tool.name],
                install_hints=[f"{tool.name}: {tool.install_hint}"],
                manual_alternatives=[tool.manual_alternative],
            )

        warnings: list[str] = []
        if mode == "text":
            warnings.append(".doc 포맷은 PDF 변환만 지원해 PDF로 변환했습니다.")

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
