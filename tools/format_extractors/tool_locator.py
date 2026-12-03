"""외부 선택 CLI 탐지(ENV → PATH → OS 표준 설치 위치) 및 진단 모듈."""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from .contracts import ToolStatus

TOOL_SPECS: dict[str, dict[str, object]] = {
    "rhwp": {
        "env": "JOB_MANAGER_RHWP",
        "bins": ("rhwp",),
        "formats": [".hwp", ".hwpx"],
        "install_hint": "cargo install rhwp --locked --bin rhwp (Rust 툴체인 필요)",
        "manual_alternative": "한컴오피스 또는 한글 뷰어에서 PDF로 내보낸 뒤 originals/에 등록",
    },
    "auto-hwp": {
        "env": "JOB_MANAGER_AUTO_HWP",
        "bins": ("auto-hwp",),
        "formats": [".hwp", ".hwpx"],
        "install_hint": "cargo install --git https://github.com/kwakseongjae/auto-hwp auto-hwp-cli --features rhwp,pdf (Rust 툴체인 필요)",
        "manual_alternative": "한컴오피스 또는 한글 뷰어에서 PDF로 내보낸 뒤 originals/에 등록",
    },
    "photocraft-cli": {
        "env": "JOB_MANAGER_PHOTOCRAFT_CLI",
        "bins": ("photocraft-cli",),
        "formats": [".psd"],
        "install_hint": "https://github.com/storytold/photocraft/releases 에서 사전 빌드 바이너리 설치",
        "manual_alternative": "포토샵·뷰어 등에서 PNG로 내보낸 뒤 originals/에 등록",
    },
    "soffice": {
        "env": "JOB_MANAGER_SOFFICE",
        "bins": ("soffice.com", "soffice") if os.name == "nt" else ("soffice",),
        "formats": [".doc"],
        "install_hint": "LibreOffice 설치 (https://www.libreoffice.org/)",
        "manual_alternative": "워드 또는 LibreOffice에서 .docx 또는 .pdf로 저장한 뒤 originals/에 등록",
    },
}


def _standard_candidates(tool_name: str) -> list[Path]:
    """개인 경로 하드코딩 없이 OS 환경 변수·표준 번들 위치만 동적 조합한다."""
    candidates: list[Path] = []
    if tool_name == "soffice":
        if os.name == "nt":
            for env_key in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
                base = os.environ.get(env_key)
                if base:
                    prog_dir = Path(base) / "LibreOffice" / "program"
                    candidates.append(prog_dir / "soffice.com")
                    candidates.append(prog_dir / "soffice.exe")
        elif sys.platform == "darwin":
            candidates.append(Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"))
    elif tool_name in ("rhwp", "auto-hwp", "photocraft-cli"):
        suffix = ".exe" if os.name == "nt" else ""
        candidates.append(Path.home() / ".cargo" / "bin" / f"{tool_name}{suffix}")
    return candidates


class ToolLocator:
    """ENV → PATH → OS 표준 설치 위치 순서로 외부 선택 CLI 바이너리를 탐지한다."""

    def __init__(self) -> None:
        self.warnings: list[str] = []
        self._cache: dict[str, ToolStatus] = {}

    def find(self, tool_name: str) -> ToolStatus:
        if tool_name in self._cache:
            return self._cache[tool_name]
        spec = TOOL_SPECS[tool_name]
        env_var = str(spec["env"])
        bins = tuple(spec["bins"])  # type: ignore[arg-type]
        formats = list(spec["formats"])  # type: ignore[arg-type]
        install_hint = str(spec["install_hint"])
        manual_alt = str(spec["manual_alternative"])

        found_path: str | None = None
        source: str | None = None

        env_val = os.environ.get(env_var, "").strip()
        if env_val:
            env_path = Path(env_val)
            if env_path.is_file():
                found_path = str(env_path.resolve())
                source = "env"
            else:
                self.warnings.append(
                    f"환경 변수 {env_var} 경로가 유효하지 않아 PATH/표준 위치 탐색으로 폴백합니다: {env_val}"
                )

        if found_path is None:
            for binary in bins:
                which_path = shutil.which(binary)
                if which_path:
                    found_path = str(Path(which_path).resolve())
                    source = "path"
                    break

        if found_path is None:
            for cand in _standard_candidates(tool_name):
                if cand.is_file():
                    found_path = str(cand.resolve())
                    source = "standard"
                    break

        status = ToolStatus(
            name=tool_name,
            available=found_path is not None,
            path=found_path,
            source=source,
            formats=formats,
            install_hint=install_hint,
            manual_alternative=manual_alt,
        )
        self._cache[tool_name] = status
        return status

    def all_statuses(self) -> list[ToolStatus]:
        return [self.find(name) for name in TOOL_SPECS]
