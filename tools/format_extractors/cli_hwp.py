"""선택 외부 도구 어댑터: rhwp / auto-hwp / rhwp-python(격리 자식 프로세스) (.hwp, .hwpx)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from .contracts import (
    ExtractResult,
    ToolStatus,
    run_cli_subprocess,
)

_RHWP_PYTHON_RUNNER = """\
import json, sys
from pathlib import Path
import rhwp


def _extract_blocks(blocks, out, counts):
    for b in blocks or ():
        if not isinstance(b, dict):
            continue
        kind = b.get("kind")
        if kind == "paragraph":
            t = (b.get("text") or "").strip()
            if t:
                out.append(t)
        elif kind == "list_item":
            t = (b.get("text") or "").strip()
            marker = (b.get("marker") or "").strip()
            if t:
                out.append(f"{marker} {t}".strip() if marker else t)
        elif kind == "formula":
            counts["formulas"] += 1
            f = (b.get("text_alt") or b.get("script") or "").strip()
            if f:
                out.append(f)
        elif kind == "picture":
            counts["pictures"] += 1
            for key in ("caption", "description"):
                val = b.get(key)
                if isinstance(val, str) and val.strip():
                    out.append(val.strip())
        elif kind == "table":
            counts["tables"] += 1
            rows_map = {}
            for cell in b.get("cells") or ():
                if not isinstance(cell, dict):
                    continue
                r_idx = int(cell.get("row", 0))
                c_idx = int(cell.get("col", 0))
                rows_map.setdefault(r_idx, []).append((c_idx, cell))
            for r_idx in sorted(rows_map):
                row_cells = []
                for _, cell in sorted(rows_map[r_idx], key=lambda item: item[0]):
                    cell_lines = []
                    _extract_blocks(cell.get("blocks") or (), cell_lines, counts)
                    joined = " ".join(x.strip() for x in cell_lines if x.strip())
                    if joined:
                        row_cells.append(joined)
                if row_cells:
                    out.append(" | ".join(row_cells))
        else:
            sub = b.get("blocks")
            if isinstance(sub, list):
                _extract_blocks(sub, out, counts)
            elif isinstance(b.get("text"), str) and b["text"].strip():
                out.append(b["text"].strip())


inp, text_out, pdf_out = sys.argv[1], sys.argv[2], sys.argv[3]
doc = rhwp.parse(inp)
counts = {"tables": 0, "pictures": 0, "formulas": 0}
res = {"text_len": 0, "pdf_ok": False, "pdf_err": "", "table_count": 0, "picture_count": 0, "formula_count": 0}

if text_out:
    lines = []
    ir_fn = getattr(doc, "to_ir_json", None)
    if callable(ir_fn):
        ir = json.loads(ir_fn())
        if isinstance(ir, dict):
            _extract_blocks(ir.get("body") or (), lines, counts)
            furniture = ir.get("furniture")
            if isinstance(furniture, dict):
                labels = (
                    ("page_headers", "머리글"),
                    ("page_footers", "바닥글"),
                    ("footnotes", "각주"),
                    ("endnotes", "미주"),
                )
                for fkey, label in labels:
                    flines = []
                    _extract_blocks(furniture.get(fkey) or (), flines, counts)
                    if flines:
                        lines.append(f"[{label}]")
                        lines.extend(flines)
    txt = "\\n".join(lines).strip()
    if not txt:
        txt = (doc.extract_text() or "").strip()
    Path(text_out).write_text(txt + ("\\n" if txt else ""), encoding="utf-8", newline="\\n")
    res["text_len"] = len(txt)
    res["table_count"] = counts["tables"]
    res["picture_count"] = counts["pictures"]
    res["formula_count"] = counts["formulas"]

if pdf_out:
    try:
        doc.export_pdf(pdf_out)
        res["pdf_ok"] = Path(pdf_out).is_file()
        if not res["pdf_ok"]:
            res["pdf_err"] = "export_pdf 호출 후 rendered.pdf가 생성되지 않았습니다."
    except Exception as exc:
        res["pdf_err"] = str(exc)

print(json.dumps(res, ensure_ascii=False))
"""


def _missing_result(input_path: Path, statuses: list[ToolStatus]) -> ExtractResult:
    return ExtractResult(
        status="missing_tool",
        input_path=str(input_path),
        format=input_path.suffix.lower(),
        adapter="cli_hwp",
        summary="HWP 처리용 외부 도구(rhwp, auto-hwp 또는 선택 rhwp-python)가 설치되어 있지 않습니다.",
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
        statuses = [
            locator.find("rhwp"),
            locator.find("auto-hwp"),
            locator.find("rhwp-python"),
        ]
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
            res = (
                self._run_with_python_module(tool, input_path, out_dir, mode)
                if tool.name == "rhwp-python"
                else self._run_with_tool(tool, input_path, out_dir, mode)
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
                    hint = (
                        " (rhwp PDF 내보내기는 --features native-skia 빌드가 필요할 수 있습니다)"
                        if tool.name == "rhwp"
                        else ""
                    )
                    pdf_err = f"{tool.name} PDF 변환 실패(코드 {proc.returncode}){hint}: {stderr}"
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

    def _run_with_python_module(
        self,
        tool: ToolStatus,
        input_path: Path,
        out_dir: Path,
        mode: str,
    ) -> ExtractResult:
        """rhwp-python(비공식 PyO3 바인딩)을 -B 격리 자식 프로세스로 호출한다."""
        ext = input_path.suffix.lower()
        want_text = mode in ("auto", "text", "both")
        want_pdf = mode in ("visual", "both")
        text_file = out_dir / "content.txt" if want_text else None
        pdf_file = out_dir / "rendered.pdf" if want_pdf else None
        cmd = [
            sys.executable,
            "-B",
            "-c",
            _RHWP_PYTHON_RUNNER,
            str(input_path),
            str(text_file) if text_file else "",
            str(pdf_file) if pdf_file else "",
        ]
        try:
            proc = run_cli_subprocess(cmd)
        except subprocess.TimeoutExpired:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=f"{self.name}:{tool.name}",
                tool_path=tool.path,
                summary="rhwp-python 실행 타임아웃(60초 초과)",
                manual_alternatives=[tool.manual_alternative],
            )
        if proc.returncode != 0:
            stderr = (proc.stderr or proc.stdout or "").strip()[:300]
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=f"{self.name}:{tool.name}",
                tool_path=tool.path,
                summary=f"rhwp-python 실행 실패(코드 {proc.returncode}): {stderr}",
                install_hints=[f"{tool.name}: {tool.install_hint}"],
                manual_alternatives=[tool.manual_alternative],
            )
        try:
            payload = json.loads((proc.stdout or "").strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError, ValueError) as exc:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=f"{self.name}:{tool.name}",
                tool_path=tool.path,
                summary=f"rhwp-python 출력 파싱 실패: {exc}",
                manual_alternatives=[tool.manual_alternative],
            )

        artifacts: list[dict[str, str]] = []
        warnings: list[str] = []
        text_len = int(payload.get("text_len", 0))
        table_count = int(payload.get("table_count", 0))
        picture_count = int(payload.get("picture_count", 0))
        if want_text and text_file and text_file.is_file():
            artifacts.append({"kind": "text", "path": str(text_file)})
        pdf_generated = False
        if want_pdf:
            if payload.get("pdf_ok") and pdf_file and pdf_file.is_file():
                artifacts.append({"kind": "pdf", "path": str(pdf_file)})
                pdf_generated = True
            else:
                pdf_err = str(payload.get("pdf_err") or "PDF 생성 실패")
                if want_text and artifacts:
                    warnings.append(f"PDF 미생성(텍스트는 보존됨): rhwp-python {pdf_err}")
                else:
                    return ExtractResult(
                        status="error",
                        input_path=str(input_path),
                        format=ext,
                        adapter=f"{self.name}:{tool.name}",
                        tool_path=tool.path,
                        summary=f"rhwp-python PDF 변환 실패: {pdf_err}",
                        install_hints=[f"{tool.name}: {tool.install_hint}"],
                        manual_alternatives=[tool.manual_alternative],
                    )

        if not pdf_generated:
            if table_count > 0:
                warnings.append(
                    f"표 {table_count}건이 감지되었습니다(셀 텍스트 추출 완료; 병합 레이아웃 대조가 필요하면 --mode both 사용)."
                )
            if picture_count > 0:
                warnings.append(
                    f"임베디드 이미지(그림·캡처 표) {picture_count}건이 감지되었습니다(이미지 내부 텍스트·수치 확인이 필요하면 --mode both로 PDF 대조)."
                )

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
