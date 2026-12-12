"""외부 선택 CLI 및 선택 Python 모듈 탐지(ENV → PATH → OS 표준 설치 위치 / Python 모듈) 진단 모듈."""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from .contracts import ToolStatus

if TYPE_CHECKING:
    from .user_config import CustomAdapterSpec

_WINDOWS_BATCH_EXTS = frozenset({".bat", ".cmd"})


def _is_windows_batch_script(candidate: Path) -> bool:
    """Windows 환경에서 cmd.exe 경유 명령 주입 위험이 있는 .bat/.cmd(원본 및 resolve 최종 경로) 여부를 판정한다."""
    if os.name != "nt":
        return False
    if candidate.suffix.lower() in _WINDOWS_BATCH_EXTS:
        return True
    try:
        if candidate.resolve().suffix.lower() in _WINDOWS_BATCH_EXTS:
            return True
    except OSError:
        pass
    return False

TOOL_SPECS: dict[str, dict[str, object]] = {
    "rhwp": {
        "env": "JOB_MANAGER_RHWP",
        "bins": ("rhwp",),
        "formats": [".hwp", ".hwpx"],
        "install_hint": "cargo install rhwp --features native-skia --locked --bin rhwp (Rust 툴체인 필요; 텍스트 전용은 --features 생략 가능)",
        "manual_alternative": "한컴오피스 또는 한글 뷰어에서 PDF로 내보낸 뒤 originals/에 등록",
    },
    "auto-hwp": {
        "env": "JOB_MANAGER_AUTO_HWP",
        "bins": ("auto-hwp",),
        "formats": [".hwp", ".hwpx"],
        "install_hint": "cargo install --git https://github.com/kwakseongjae/auto-hwp auto-hwp-cli --features rhwp,pdf (Rust 툴체인 필요)",
        "manual_alternative": "한컴오피스 또는 한글 뷰어에서 PDF로 내보낸 뒤 originals/에 등록",
    },
    "rhwp-python": {
        "kind": "python_module",
        "module": "rhwp",
        "env": "",
        "bins": (),
        "formats": [".hwp", ".hwpx"],
        "install_hint": "pip install rhwp-python (비공식 커뮤니티 PyO3 바인딩, Rust 불필요)",
        "manual_alternative": "한컴오피스 또는 한글 뷰어에서 PDF로 내보낸 뒤 originals/에 등록",
    },
    "photocraft-cli": {
        "env": "JOB_MANAGER_PHOTOCRAFT_CLI",
        "bins": ("photocraft-cli",),
        "formats": [".psd"],
        "install_hint": "https://github.com/storytold/photocraft/releases 에서 사전 빌드 바이너리 설치",
        "manual_alternative": "포토샵·뷰어 등에서 PNG로 내보낸 뒤 originals/에 등록",
    },
    "wordcraft-cli": {
        "env": "JOB_MANAGER_WORDCRAFT_CLI",
        "bins": ("wordcraft-cli",),
        "formats": [".doc"],
        "install_hint": "https://github.com/storytold/wordcraft/releases 에서 사전 빌드 바이너리/설치기 설치",
        "manual_alternative": "워드 또는 LibreOffice에서 .docx 또는 .pdf로 저장한 뒤 originals/에 등록",
    },
    "pdfcraft-cli": {
        "env": "JOB_MANAGER_PDFCRAFT_CLI",
        "bins": ("pdfcraft-cli",),
        "formats": [".pdf"],
        "install_hint": "https://github.com/storytold/pdfcraft/releases 에서 사전 빌드 설치기/바이너리 설치",
        "manual_alternative": "Claude Code·Antigravity는 내장 PDF 읽기를 바로 사용. 텍스트 전용 로컬 모델은 PDF 뷰어에서 텍스트(.txt/.md)로 내보내 originals/에 등록",
    },
    "soffice": {
        "env": "JOB_MANAGER_SOFFICE",
        "bins": ("soffice.com", "soffice") if os.name == "nt" else ("soffice",),
        "formats": [".doc"],
        "install_hint": "LibreOffice 설치 (https://www.libreoffice.org/)",
        "manual_alternative": "워드 또는 LibreOffice에서 .docx 또는 .pdf로 저장한 뒤 originals/에 등록",
    },
}


def _find_python_module(module_name: str) -> str | None:
    """외부 Python 모듈을 임포트하지 않고 설치 여부만 탐지한다."""
    spec = importlib.util.find_spec(module_name)
    if spec is None:
        return None
    return spec.origin or f"python:{module_name}"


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
    elif tool_name in ("photocraft-cli", "wordcraft-cli", "pdfcraft-cli"):
        app_dirs = {
            "photocraft-cli": "PhotoCraft",
            "wordcraft-cli": "WordCraft",
            "pdfcraft-cli": "PdfCraft",
        }
        app_dir = app_dirs[tool_name]
        suffix = ".exe" if os.name == "nt" else ""
        if os.name == "nt":
            local_app = os.environ.get("LOCALAPPDATA")
            if local_app:
                candidates.append(Path(local_app) / "Programs" / "ArtCraft" / app_dir / f"{tool_name}{suffix}")
                candidates.append(Path(local_app) / "ArtCraft" / app_dir / f"{tool_name}{suffix}")
            for env_key in ("PROGRAMFILES", "PROGRAMFILES(X86)"):
                base = os.environ.get(env_key)
                if base:
                    candidates.append(Path(base) / "ArtCraft" / app_dir / f"{tool_name}{suffix}")
                    candidates.append(Path(base) / app_dir / f"{tool_name}{suffix}")
        elif sys.platform == "darwin":
            candidates.append(Path(f"/Applications/{app_dir}.app/Contents/MacOS/{tool_name}"))
            candidates.append(Path("/usr/local/bin") / tool_name)
            candidates.append(Path.home() / ".local" / "bin" / tool_name)
        else:
            candidates.append(Path.home() / ".local" / "bin" / tool_name)
        candidates.append(Path.home() / ".cargo" / "bin" / f"{tool_name}{suffix}")
    elif tool_name in ("rhwp", "auto-hwp"):
        suffix = ".exe" if os.name == "nt" else ""
        candidates.append(Path.home() / ".cargo" / "bin" / f"{tool_name}{suffix}")
    return candidates


class ToolLocator:
    """ENV → PATH → OS 표준 설치 위치(또는 선택 Python 모듈) 순서로 외부 도구를 탐지한다."""

    def __init__(self) -> None:
        self.warnings: list[str] = []
        self._cache: dict[str, ToolStatus] = {}

    def find(self, tool_name: str) -> ToolStatus:
        if tool_name in self._cache:
            return self._cache[tool_name]
        spec = TOOL_SPECS[tool_name]
        formats = list(spec["formats"])  # type: ignore[arg-type]
        install_hint = str(spec["install_hint"])
        manual_alt = str(spec["manual_alternative"])

        found_path: str | None = None
        source: str | None = None

        if spec.get("kind") == "python_module":
            mod_origin = _find_python_module(str(spec["module"]))
            if mod_origin is not None:
                found_path = mod_origin
                source = "python"
        else:
            env_var = str(spec["env"])
            bins = tuple(spec["bins"])  # type: ignore[arg-type]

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

    def find_custom(self, spec: CustomAdapterSpec) -> ToolStatus:
        """사용자 정의 어댑터 실행 파일을 ENV → 절대경로 → PATH 순으로 탐지한다."""
        cache_key = f"custom:{spec.id}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        found_path: str | None = None
        source: str | None = None
        batch_hint = "네이티브 .exe 또는 command: 'python', args: ['script.py', ...] 형태를 사용하세요."

        if spec.env:
            env_val = os.environ.get(spec.env, "").strip()
            if env_val:
                env_path = Path(env_val)
                if not env_path.is_file():
                    self.warnings.append(
                        f"사용자 어댑터({cache_key}) 환경 변수 {spec.env} 경로가 유효하지 않아 command 탐색으로 폴백합니다: {env_val}"
                    )
                elif _is_windows_batch_script(env_path):
                    self.warnings.append(
                        f"사용자 어댑터({cache_key}) 환경 변수 {spec.env}의 .bat/.cmd 실행 파일({env_val})은 Windows 명령 주입 위험으로 차단되어 command 탐색으로 폴백합니다. {batch_hint}"
                    )
                else:
                    found_path = str(env_path.resolve())
                    source = "env"

        if found_path is None:
            cmd_has_sep = "/" in spec.command or "\\" in spec.command or Path(spec.command).is_absolute()
            if cmd_has_sep:
                cmd_path = Path(spec.command)
                if cmd_path.is_file():
                    if _is_windows_batch_script(cmd_path):
                        self.warnings.append(
                            f"사용자 어댑터({cache_key})의 .bat/.cmd 실행 파일({spec.command})은 Windows 명령 주입 위험으로 차단했습니다. {batch_hint}"
                        )
                    else:
                        found_path = str(cmd_path.resolve())
                        source = "custom"
            else:
                which_path = shutil.which(spec.command)
                if which_path:
                    resolved_which = Path(which_path)
                    if _is_windows_batch_script(resolved_which):
                        self.warnings.append(
                            f"사용자 어댑터({cache_key}) PATH 탐색 결과의 .bat/.cmd 실행 파일({which_path})은 Windows 명령 주입 위험으로 차단했습니다. {batch_hint}"
                        )
                    else:
                        found_path = str(resolved_which.resolve())
                        source = "path"

        status = ToolStatus(
            name=cache_key,
            available=found_path is not None,
            path=found_path,
            source=source,
            formats=list(spec.extensions),
            install_hint=spec.install_hint,
            manual_alternative=spec.manual_alternative,
        )
        self._cache[cache_key] = status
        return status
