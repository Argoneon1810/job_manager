"""선택 외부 CLI 어댑터: pdfcraft-cli (.pdf → 읽기 순서 텍스트 · 페이지 PNG)."""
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

MAX_VISUAL_PAGES = 10


def _missing_pdf_result(input_path: Path, status: ToolStatus) -> ExtractResult:
    return ExtractResult(
        status="missing_tool",
        input_path=str(input_path),
        format=".pdf",
        adapter="cli_pdf",
        summary="PDF 텍스트·이미지 추출용 외부 CLI(pdfcraft-cli)가 설치되어 있지 않습니다.",
        missing_tools=[status.name],
        install_hints=[f"{status.name}: {status.install_hint}"],
        manual_alternatives=[status.manual_alternative],
    )


def _extract_page_count(info_payload: Any) -> int | None:
    if not isinstance(info_payload, dict):
        return None
    for key in ("page_count", "pages", "pageCount", "num_pages"):
        val = info_payload.get(key)
        if isinstance(val, int) and val > 0:
            return val
    return None


class CliPdfExtractor:
    name = "cli_pdf"
    extensions = (".pdf",)

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        st = locator.find("pdfcraft-cli")
        return st.available, [st]

    def inspect(self, input_path: Path, locator: Any, repo_root: Path | None = None) -> dict[str, Any]:
        avail, statuses = self.check_available("auto", locator)
        return {
            "input_path": str(input_path),
            "format": ".pdf",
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
            return _missing_pdf_result(input_path, tool)

        want_text = mode in ("auto", "text", "both")
        want_visual = mode in ("visual", "both")
        artifacts: list[dict[str, str]] = []
        warnings: list[str] = []
        text_len = 0
        page_count: int | None = None

        # Best-effort JSON metadata via `pdfcraft-cli info <file.pdf>`
        try:
            info_proc = run_cli_subprocess([tool.path, "info", str(input_path)])
            if info_proc.returncode == 0 and (info_proc.stdout or "").strip():
                try:
                    parsed = json.loads(info_proc.stdout)
                    page_count = _extract_page_count(parsed)
                    info_file = out_dir / "info.json"
                    info_file.write_text(
                        json.dumps(parsed, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8",
                        newline="\n",
                    )
                    artifacts.append({"kind": "json", "path": str(info_file)})
                except json.JSONDecodeError:
                    warnings.append("pdfcraft-cli info 출력을 JSON으로 해석하지 못해 메타 저장을 건너뛰었습니다.")
        except subprocess.TimeoutExpired:
            warnings.append("pdfcraft-cli info 조회 타임아웃(60초 초과)으로 메타 저장을 건너뛰었습니다.")

        if want_text:
            try:
                proc = run_cli_subprocess([tool.path, "text", str(input_path)])
            except subprocess.TimeoutExpired:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".pdf",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary="pdfcraft-cli 텍스트 추출 타임아웃(60초 초과)",
                    manual_alternatives=[tool.manual_alternative],
                )
            if proc.returncode != 0:
                stderr = (proc.stderr or proc.stdout or "").strip()[:300]
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=".pdf",
                    adapter=f"{self.name}:{tool.name}",
                    tool_path=tool.path,
                    summary=f"pdfcraft-cli 텍스트 추출 실패(코드 {proc.returncode}): {stderr}",
                    manual_alternatives=[tool.manual_alternative],
                )
            text = (proc.stdout or "").strip()
            text_file = out_dir / "content.txt"
            text_file.write_text(text + ("\n" if text else ""), encoding="utf-8", newline="\n")
            artifacts.append({"kind": "text", "path": str(text_file)})
            text_len = len(text)
            if text_len == 0:
                warnings.append(
                    "PDF에서 추출된 텍스트가 0자입니다(스캔 이미지 PDF일 수 있습니다). --mode visual 또는 OCR/수동 확인을 검토하세요."
                )

        rendered_count = 0
        if want_visual:
            target_pages = page_count if page_count is not None else 1
            if target_pages > MAX_VISUAL_PAGES:
                warnings.append(
                    f"PDF 총 {target_pages}쪽 중 앞 {MAX_VISUAL_PAGES}쪽만 PNG로 렌더링했습니다."
                )
                target_pages = MAX_VISUAL_PAGES
            render_err: str | None = None
            for page_no in range(1, target_pages + 1):
                png_file = out_dir / f"page-{page_no:02d}.png"
                cmd = [
                    tool.path,
                    "render",
                    str(input_path),
                    "--page",
                    str(page_no),
                    "--dpi",
                    "96",
                    "--out",
                    str(png_file),
                ]
                try:
                    rproc = run_cli_subprocess(cmd)
                    if rproc.returncode != 0:
                        stderr = (rproc.stderr or rproc.stdout or "").strip()[:300]
                        render_err = f"pdfcraft-cli {page_no}쪽 렌더링 실패(코드 {rproc.returncode}): {stderr}"
                        break
                    if not png_file.is_file():
                        render_err = f"pdfcraft-cli가 종료 코드 0을 반환했으나 {png_file.name}이 생성되지 않았습니다."
                        break
                    artifacts.append({"kind": "image", "path": str(png_file)})
                    rendered_count += 1
                except subprocess.TimeoutExpired:
                    render_err = f"pdfcraft-cli {page_no}쪽 렌더링 타임아웃(60초 초과)"
                    break

            if render_err:
                if want_text and any(a["kind"] == "text" for a in artifacts):
                    warnings.append(f"일부/전체 PNG 미생성(텍스트는 보존됨): {render_err}")
                else:
                    return ExtractResult(
                        status="error",
                        input_path=str(input_path),
                        format=".pdf",
                        adapter=f"{self.name}:{tool.name}",
                        tool_path=tool.path,
                        summary=render_err,
                        manual_alternatives=[tool.manual_alternative],
                    )

        summary_parts: list[str] = []
        if want_text:
            summary_parts.append(f"텍스트 {text_len}자")
        if rendered_count:
            summary_parts.append(f"PNG {rendered_count}쪽 렌더링")
        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=".pdf",
            adapter=f"{self.name}:{tool.name}",
            tool_path=tool.path,
            out_dir=str(out_dir),
            artifacts=artifacts,
            summary=", ".join(summary_parts) + " 완료",
            warnings=warnings,
        )
