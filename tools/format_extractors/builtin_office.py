"""Python 3 표준 라이브러리 기반 XML 오피스 문서(.hwpx, .docx, .pptx) 추출기."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

from .contracts import (
    MAX_EXTRACT_BYTES,
    ExtractResult,
    ExtractSecurityError,
    ToolStatus,
    read_zip_member_bounded,
)

_SLIDE_NUM = re.compile(r"ppt/slides/slide(\d+)\.xml$", re.I)
_NOTE_NUM = re.compile(r"ppt/notesSlides/notesSlide(\d+)\.xml$", re.I)
_HWPX_SEC = re.compile(r"Contents/section(\d+)\.xml$", re.I)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _parse_xml_safe(xml_bytes: bytes) -> ET.Element:
    """DTD/엔티티 선언(XML 폭탄 위험)을 거부하고 XML을 파싱한다."""
    upper_head = xml_bytes[:4096].upper()
    if b"<!DOCTYPE" in upper_head or b"<!ENTITY" in upper_head:
        raise ExtractSecurityError("DTD 또는 ENTITY 선언이 포함된 XML 문서를 차단했습니다.")
    return ET.fromstring(xml_bytes)


def _extract_docx_xml(xml_bytes: bytes) -> str:
    """DOCX XML에서 문단·표·텍스트 상자 텍스트를 추출하고 삭제 추적(w:del/w:delText)을 제외한다."""
    root = _parse_xml_safe(xml_bytes)
    lines: list[str] = []

    def walk(elem: ET.Element, buf: list[str]) -> None:
        name = _local(elem.tag)
        if name in ("del", "delText"):
            return
        if name == "t" and elem.text:
            buf.append(elem.text)
            return
        if name == "tab":
            buf.append("\t")
            return
        if name in ("br", "cr"):
            buf.append("\n")
            return
        if name == "p":
            p_buf: list[str] = []
            for child in elem:
                walk(child, p_buf)
            text = "".join(p_buf).strip()
            if text:
                lines.append(text)
            return
        for child in elem:
            walk(child, buf)

    walk(root, [])
    return "\n".join(lines)


def _extract_pptx_xml(xml_bytes: bytes) -> str:
    root = _parse_xml_safe(xml_bytes)
    lines: list[str] = []
    for p in root.iter():
        if _local(p.tag) == "p":
            parts = [el.text for el in p.iter() if _local(el.tag) == "t" and el.text]
            joined = "".join(parts).strip()
            if joined:
                lines.append(joined)
    return "\n".join(lines)


def _extract_hwpx_xml(xml_bytes: bytes) -> str:
    """HWPX XML을 재귀 순회해 문단과 중첩 표(<hp:tbl>) 셀 텍스트를 중복 없이 추출한다."""
    root = _parse_xml_safe(xml_bytes)
    lines: list[str] = []

    def walk(elem: ET.Element, out: list[str], p_buf: list[str] | None) -> None:
        name = _local(elem.tag)
        if name == "tbl":
            for child in elem:
                if _local(child.tag) == "tr":
                    row_cells: list[str] = []
                    for tc in child:
                        if _local(tc.tag) == "tc":
                            cell_lines: list[str] = []
                            for sub in tc:
                                walk(sub, cell_lines, None)
                            joined = " ".join(x.strip() for x in cell_lines if x.strip())
                            if joined:
                                row_cells.append(joined)
                    if row_cells:
                        out.append(" | ".join(row_cells))
            return
        if name == "p":
            cur_buf: list[str] = []
            nested_out: list[str] = []
            for child in elem:
                walk(child, nested_out, cur_buf)
            text = "".join(cur_buf).strip()
            if text:
                out.append(text)
            out.extend(nested_out)
            return
        if name == "t":
            parts: list[str] = []
            if elem.text:
                parts.append(elem.text)
            for child in elem:
                cname = _local(child.tag)
                if cname == "tab":
                    parts.append("\t")
                elif cname in ("lineBreak", "br"):
                    parts.append("\n")
                elif cname in ("fwSpace", "nbSpace"):
                    parts.append(" ")
                if child.tail:
                    parts.append(child.tail)
            chunk = "".join(parts)
            if chunk:
                if p_buf is not None:
                    p_buf.append(chunk)
                else:
                    stripped = chunk.strip()
                    if stripped:
                        out.append(stripped)
            return
        for child in elem:
            walk(child, out, p_buf)

    walk(root, lines, None)
    return "\n".join(lines)


class BuiltinOfficeExtractor:
    name = "builtin_office"
    extensions = (".hwpx", ".docx", ".pptx")

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        return True, []

    def inspect(self, input_path: Path, locator: Any, repo_root: Path | None = None) -> dict[str, Any]:
        return {
            "input_path": str(input_path),
            "format": input_path.suffix.lower(),
            "supported": True,
            "adapter": self.name,
            "available": True,
            "missing_tools": [],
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
        ext = input_path.suffix.lower()
        warnings: list[str] = []
        if ext in (".docx", ".pptx") and mode in ("visual", "both"):
            warnings.append(f"{ext} 포맷은 시각 변환을 지원하지 않아 텍스트만 추출했습니다.")

        remaining = MAX_EXTRACT_BYTES
        sections: list[str] = []
        try:
            with zipfile.ZipFile(input_path, "r") as zf:
                names = zf.namelist()
                media = self._detect_media(ext, names)
                if media:
                    sample = ", ".join(media[:5])
                    more = f" 외 {len(media) - 5}건" if len(media) > 5 else ""
                    warnings.append(
                        f"임베디드 미디어/차트 {len(media)}건 감지({sample}{more}) — 텍스트 추출에 포함되지 않으므로 필요 시 원본 확인 또는 못 읽은 것에 기록하세요."
                    )

                if ext == ".docx":
                    targets = [n for n in names if n == "word/document.xml"]
                    targets += sorted(n for n in names if re.match(r"word/header\d+\.xml$", n, re.I))
                    targets += sorted(n for n in names if re.match(r"word/footer\d+\.xml$", n, re.I))
                    for extra in ("word/footnotes.xml", "word/endnotes.xml"):
                        if extra in names:
                            targets.append(extra)
                    for target in targets:
                        data = read_zip_member_bounded(zf, zf.getinfo(target), remaining)
                        remaining -= len(data)
                        chunk = _extract_docx_xml(data)
                        if chunk:
                            sections.append(chunk)
                elif ext == ".pptx":
                    slides = sorted(
                        (int(m.group(1)), n)
                        for n in names
                        if (m := _SLIDE_NUM.match(n))
                    )
                    notes = {
                        int(m.group(1)): n
                        for n in names
                        if (m := _NOTE_NUM.match(n))
                    }
                    for num, slide_name in slides:
                        data = read_zip_member_bounded(zf, zf.getinfo(slide_name), remaining)
                        remaining -= len(data)
                        body = _extract_pptx_xml(data)
                        block = [f"[슬라이드 {num}]"]
                        if body:
                            block.append(body)
                        if num in notes:
                            ndata = read_zip_member_bounded(zf, zf.getinfo(notes[num]), remaining)
                            remaining -= len(ndata)
                            note_text = _extract_pptx_xml(ndata)
                            if note_text:
                                block.append(f"[발표자 노트 {num}]\n{note_text}")
                        sections.append("\n".join(block))
                elif ext == ".hwpx":
                    hwpx_secs = sorted(
                        (int(m.group(1)), n)
                        for n in names
                        if (m := _HWPX_SEC.match(n))
                    )
                    for _, sec_name in hwpx_secs:
                        data = read_zip_member_bounded(zf, zf.getinfo(sec_name), remaining)
                        remaining -= len(data)
                        chunk = _extract_hwpx_xml(data)
                        if chunk:
                            sections.append(chunk)
        except (zipfile.BadZipFile, ET.ParseError, ExtractSecurityError, OSError) as exc:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=self.name,
                summary=f"{ext} 파싱 실패: {exc}",
                warnings=warnings,
            )

        content = "\n\n".join(sections).strip()
        out_file = out_dir / "content.txt"
        out_file.write_text(content + ("\n" if content else ""), encoding="utf-8", newline="\n")
        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=ext,
            adapter=self.name,
            out_dir=str(out_dir),
            artifacts=[{"kind": "text", "path": str(out_file)}],
            summary=f"텍스트 {len(content)}자 추출 완료",
            warnings=warnings,
        )

    @staticmethod
    def _detect_media(ext: str, names: list[str]) -> list[str]:
        prefixes = {
            ".docx": ("word/media/", "word/charts/"),
            ".pptx": ("ppt/media/", "ppt/charts/"),
            ".hwpx": ("BinData/",),
        }.get(ext, ())
        return sorted(
            n for n in names
            if any(n.startswith(p) for p in prefixes) and not n.endswith("/")
        )
