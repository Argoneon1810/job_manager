"""확장자·모드별 포맷 어댑터 전략 레지스트리(DIP/OCP)."""
from __future__ import annotations

from typing import Any

from .builtin_archive import MhtExtractor, ZipExtractor
from .builtin_office import BuiltinOfficeExtractor
from .cli_hwp import CliHwpExtractor
from .cli_legacy_doc import CliLegacyDocExtractor
from .cli_psd import CliPsdExtractor
from .contracts import Extractor

_OFFICE = BuiltinOfficeExtractor()
_ZIP = ZipExtractor()
_MHT = MhtExtractor()
_HWP = CliHwpExtractor()
_PSD = CliPsdExtractor()
_LEGACY_DOC = CliLegacyDocExtractor()

ALL_EXTENSIONS: tuple[str, ...] = (
    ".hwpx",
    ".hwp",
    ".psd",
    ".docx",
    ".pptx",
    ".zip",
    ".mht",
    ".mhtml",
    ".doc",
)


def resolve_chain(ext: str, mode: str = "auto") -> list[Extractor]:
    """확장자와 모드에 따른 우선순위 어댑터 체인을 반환한다."""
    norm = ext.lower()
    if norm == ".hwpx":
        return [_HWP] if mode == "visual" else [_HWP, _OFFICE]
    if norm == ".hwp":
        return [_HWP]
    if norm == ".psd":
        return [_PSD]
    if norm in (".docx", ".pptx"):
        return [_OFFICE]
    if norm == ".zip":
        return [_ZIP]
    if norm in (".mht", ".mhtml"):
        return [_MHT]
    if norm == ".doc":
        return [_LEGACY_DOC]
    return []


def format_statuses(locator: Any) -> list[dict[str, Any]]:
    """doctor 출력용 포맷별 전략 및 가용성 목록을 반환한다."""
    rows: list[dict[str, Any]] = []
    for ext in ALL_EXTENSIONS:
        chain = resolve_chain(ext, "auto")
        strategy = " -> ".join(e.name for e in chain)
        available = any(e.check_available("auto", locator)[0] for e in chain)
        rows.append({"ext": ext, "strategy": strategy, "available": available})
    return rows
