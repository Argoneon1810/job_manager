"""확장자·모드별 포맷 어댑터 전략 레지스트리(DIP/OCP)."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .builtin_archive import MhtExtractor, ZipExtractor
from .builtin_office import BuiltinOfficeExtractor
from .cli_hwp import CliHwpExtractor
from .cli_legacy_doc import CliLegacyDocExtractor
from .cli_pdf import CliPdfExtractor
from .cli_psd import CliPsdExtractor
from .contracts import Extractor
from .custom_cli import CustomCliExtractor
from .user_config import CustomAdapterSpec

_OFFICE = BuiltinOfficeExtractor()
_ZIP = ZipExtractor()
_MHT = MhtExtractor()
_HWP = CliHwpExtractor()
_PSD = CliPsdExtractor()
_LEGACY_DOC = CliLegacyDocExtractor()
_PDF = CliPdfExtractor()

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
    ".pdf",
)


_AUTO_FALLBACK_MODES: tuple[str, ...] = ("text", "both", "visual")
_ALL_MODES: tuple[str, ...] = ("auto", "text", "both", "visual")


def _builtin_chain(norm_ext: str, mode: str) -> list[Extractor]:
    if norm_ext == ".hwpx":
        return [_HWP] if mode == "visual" else [_HWP, _OFFICE]
    if norm_ext == ".hwp":
        return [_HWP]
    if norm_ext == ".psd":
        return [_PSD]
    if norm_ext in (".docx", ".pptx"):
        return [_OFFICE]
    if norm_ext == ".zip":
        return [_ZIP]
    if norm_ext in (".mht", ".mhtml"):
        return [_MHT]
    if norm_ext == ".doc":
        return [_LEGACY_DOC]
    if norm_ext == ".pdf":
        return [_PDF]
    return []


class ExtractorRegistry:
    """기본 6어댑터와 사용자 정의 어댑터(prepend/append/replace)를 조합하는 레지스트리."""

    def __init__(self, custom_specs: Sequence[CustomAdapterSpec] = ()) -> None:
        self.custom_specs: tuple[CustomAdapterSpec, ...] = tuple(custom_specs)
        self.custom_extractors: list[CustomCliExtractor] = [
            CustomCliExtractor(spec) for spec in self.custom_specs
        ]
        self.registry_warnings: list[str] = self._collect_shadow_warnings()

    def _collect_shadow_warnings(self) -> list[str]:
        warnings: list[str] = []
        seen_ext: list[str] = []
        for ex in self.custom_extractors:
            for ext in ex.extensions:
                if ext not in seen_ext:
                    seen_ext.append(ext)
        for ext in seen_ext:
            for mode in _ALL_MODES:
                matched = [
                    ex for ex in self.custom_extractors
                    if ext in ex.extensions and mode in ex.spec.modes
                ]
                replaces = [ex for ex in matched if ex.spec.priority == "replace"]
                others = [ex for ex in matched if ex.spec.priority != "replace"]
                if replaces and others:
                    rep_names = ", ".join(ex.name for ex in replaces)
                    other_names = ", ".join(ex.name for ex in others)
                    warnings.append(
                        f"{ext}({mode})에 replace 어댑터({rep_names})가 등록되어 다른 사용자 어댑터({other_names})는 실행 체인에서 제외됩니다."
                    )
        return warnings

    def _custom_for(self, norm_ext: str, mode: str) -> list[CustomCliExtractor]:
        return [
            ex for ex in self.custom_extractors
            if norm_ext in ex.extensions and mode in ex.spec.modes
        ]

    def resolve_chain(self, ext: str, mode: str = "auto") -> list[Extractor]:
        """확장자와 모드에 따른 우선순위 어댑터 체인을 반환한다."""
        norm = ext.lower()
        effective_mode = mode
        builtin = _builtin_chain(norm, effective_mode)
        matched_custom = self._custom_for(norm, effective_mode)

        if mode == "auto" and not builtin and not matched_custom:
            for fb_mode in _AUTO_FALLBACK_MODES:
                fb_builtin = _builtin_chain(norm, fb_mode)
                fb_custom = self._custom_for(norm, fb_mode)
                if fb_builtin or fb_custom:
                    effective_mode = fb_mode
                    builtin = fb_builtin
                    matched_custom = fb_custom
                    break

        replaces = [ex for ex in matched_custom if ex.spec.priority == "replace"]
        if replaces:
            return list(replaces)
        prepends = [ex for ex in matched_custom if ex.spec.priority == "prepend"]
        appends = [ex for ex in matched_custom if ex.spec.priority == "append"]
        return [*prepends, *builtin, *appends]

    def all_extensions(self) -> tuple[str, ...]:
        exts: list[str] = list(ALL_EXTENSIONS)
        seen = set(exts)
        for ex in self.custom_extractors:
            for ext in ex.extensions:
                if ext not in seen:
                    seen.add(ext)
                    exts.append(ext)
        return tuple(exts)

    def format_statuses(self, locator: Any) -> list[dict[str, Any]]:
        """doctor 출력용 포맷별 전략 및 가용성 목록을 반환한다."""
        rows: list[dict[str, Any]] = []
        for ext in self.all_extensions():
            chain = self.resolve_chain(ext, "auto")
            strategy = " -> ".join(e.name for e in chain)
            available = any(e.check_available("auto", locator)[0] for e in chain)
            rows.append({"ext": ext, "strategy": strategy, "available": available})
        return rows


_DEFAULT_REGISTRY = ExtractorRegistry()


def resolve_chain(ext: str, mode: str = "auto") -> list[Extractor]:
    """하위 호환용 기본 레지스트리(사용자 어댑터 0건) 체인 조회."""
    return _DEFAULT_REGISTRY.resolve_chain(ext, mode)


def format_statuses(locator: Any) -> list[dict[str, Any]]:
    """하위 호환용 기본 레지스트리(사용자 어댑터 0건) 포맷 상태 조회."""
    return _DEFAULT_REGISTRY.format_statuses(locator)
