"""공용 포맷 해독 툴 계층의 계약, 종료 코드, 경로 격리, 스트림 예산 유틸리티."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import os
import shutil
import signal
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Protocol

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_MISSING_TOOL = 3

TEMP_PREFIX = "job-manager-extract-"
TEMP_MARKER = ".job-manager-temp"

MAX_EXTRACT_BYTES = 200 * 1024 * 1024  # 200MB
MAX_EXTRACT_FILES = 500
MAX_ZIP_DEPTH = 2
CLI_TIMEOUT_SECONDS = 60
STREAM_CHUNK_BYTES = 65536

VALID_ARTIFACT_KINDS = frozenset(
    {"text", "pdf", "json", "image", "html", "manifest", "directory"}
)
VALID_TOOL_SOURCES = frozenset({"env", "path", "standard", "python", None})


class BoundaryError(Exception):
    """저장소 내부 임시 경로 오염 등 보안 경계 위반(종료 코드 2)."""


class ExtractSecurityError(Exception):
    """압축 공격(Zip Slip·심볼릭 링크) 또는 자원 상한 초과(종료 코드 1)."""


@dataclass
class ToolStatus:
    name: str
    available: bool
    path: str | None
    source: str | None
    formats: list[str]
    install_hint: str
    manual_alternative: str

    def __post_init__(self) -> None:
        if self.source not in VALID_TOOL_SOURCES:
            raise ValueError(f"허용되지 않은 ToolStatus.source: {self.source!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "available": self.available,
            "path": self.path,
            "source": self.source,
            "formats": list(self.formats),
            "install_hint": self.install_hint,
        }


@dataclass
class ExtractResult:
    status: str  # "ok" | "missing_tool" | "unsupported" | "error"
    input_path: str
    format: str
    adapter: str
    tool_path: str | None = None
    out_dir: str | None = None
    artifacts: list[dict[str, str]] = field(default_factory=list)
    summary: str = ""
    warnings: list[str] = field(default_factory=list)
    missing_tools: list[str] = field(default_factory=list)
    install_hints: list[str] = field(default_factory=list)
    manual_alternatives: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        for art in self.artifacts:
            kind = art.get("kind")
            if kind not in VALID_ARTIFACT_KINDS:
                raise ValueError(f"허용되지 않은 artifact kind: {kind!r}")

    def exit_code(self) -> int:
        if self.status == "ok":
            return EXIT_OK
        if self.status == "missing_tool":
            return EXIT_MISSING_TOOL
        if self.status == "unsupported":
            return EXIT_USAGE
        return EXIT_ERROR

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class Extractor(Protocol):
    name: str
    extensions: tuple[str, ...]

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        ...

    def inspect(self, input_path: Path, locator: Any, repo_root: Path | None = None) -> dict[str, Any]:
        ...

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
        ...


def is_inside_repo(path: Path, repo_root: Path) -> bool:
    """대상 경로가 repo_root 자체이거나 그 하위 경로이면 True를 반환한다."""
    try:
        resolved_path = path.resolve()
        resolved_root = repo_root.resolve()
        resolved_path.relative_to(resolved_root)
        return True
    except ValueError:
        return False


def validated_temp_root(repo_root: Path) -> Path:
    """OS 임시 루트를 확인하고 저장소 내부를 가리키면 BoundaryError를 발생시킨다."""
    temp_root = Path(tempfile.gettempdir()).resolve()
    if is_inside_repo(temp_root, repo_root):
        raise BoundaryError(
            f"OS 임시 루트({temp_root})가 저장소 루트({repo_root.resolve()}) 내부를 가리켜 거부했습니다."
        )
    return temp_root


def create_extract_temp_dir(repo_root: Path) -> Path:
    """저장소 밖 OS 임시 폴더에 마커 파일이 포함된 추출용 디렉터리를 생성한다."""
    temp_root = validated_temp_root(repo_root)
    temp_dir = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=str(temp_root)))
    (temp_dir / TEMP_MARKER).write_text("job_manager_extract_temp\n", encoding="utf-8")
    return temp_dir


def verify_cleanup_target(target: Path, repo_root: Path) -> tuple[bool, str]:
    """cleanup 3중 검증(접두사·마커·저장소 외부)을 수행한다."""
    resolved = target.resolve()
    if not resolved.exists() or not resolved.is_dir():
        return False, f"대상 폴더가 존재하지 않거나 디렉터리가 아닙니다: {resolved}"
    if not resolved.name.startswith(TEMP_PREFIX):
        return False, f"접두사({TEMP_PREFIX})가 일치하지 않아 삭제를 거부했습니다: {resolved}"
    marker = resolved / TEMP_MARKER
    if not marker.is_file():
        return False, f"마커 파일({TEMP_MARKER})이 없어 삭제를 거부했습니다: {resolved}"
    if is_inside_repo(resolved, repo_root):
        return False, f"저장소 루트 내부 경로는 삭제할 수 없습니다: {resolved}"
    return True, ""


def safe_cleanup_dir(target: Path, repo_root: Path) -> tuple[bool, str]:
    """3중 검증을 통과한 추출 임시 폴더만 삭제한다."""
    ok, reason = verify_cleanup_target(target, repo_root)
    if not ok:
        return False, reason
    shutil.rmtree(target.resolve())
    return True, str(target.resolve())


def find_stale_temp_dirs(repo_root: Path) -> list[str]:
    """OS 임시 루트에서 3중 검증을 통과하는 잔존 추출 폴더 목록을 반환한다."""
    try:
        temp_root = validated_temp_root(repo_root)
    except BoundaryError:
        return []
    stale: list[str] = []
    try:
        for child in temp_root.iterdir():
            if child.is_dir() and child.name.startswith(TEMP_PREFIX):
                ok, _ = verify_cleanup_target(child, repo_root)
                if ok:
                    stale.append(str(child.resolve()))
    except OSError:
        return []
    return sorted(stale)


def read_zip_member_bounded(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    remaining_bytes: int,
) -> bytes:
    """헤더 사전 검사 + 실제 스트림 청크 카운트로 ZIP 멤버를 안전하게 읽는다."""
    if info.file_size > remaining_bytes:
        raise ExtractSecurityError(
            f"압축 해제 크기 상한({MAX_EXTRACT_BYTES // (1024 * 1024)}MB)을 초과했습니다: {info.filename}"
        )
    chunks: list[bytes] = []
    total = 0
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(STREAM_CHUNK_BYTES)
            if not chunk:
                break
            total += len(chunk)
            if total > remaining_bytes:
                raise ExtractSecurityError(
                    f"실제 스트림 해제 크기가 상한({MAX_EXTRACT_BYTES // (1024 * 1024)}MB)을 초과했습니다: {info.filename}"
                )
            chunks.append(chunk)
    return b"".join(chunks)


def _terminate_process_tree(proc: subprocess.Popen[str]) -> None:
    """타임아웃 시 자식 프로세스 트리까지 강제 종료해 파이프 핸들 고아 대기를 막는다."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                timeout=10,
            )
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:  # noqa: BLE001
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run_cli_subprocess(
    cmd: list[str],
    timeout: int = CLI_TIMEOUT_SECONDS,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    """shell=False 리스트 인자와 프로세스 트리 타임아웃 종료로 외부 CLI를 안전하게 실행한다."""
    popen_kwargs: dict[str, Any] = {
        "shell": False,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "cwd": str(cwd) if cwd else None,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _terminate_process_tree(proc)
        try:
            proc.communicate(timeout=5)
        except Exception:  # noqa: BLE001
            for pipe in (proc.stdout, proc.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except OSError:
                        pass
            try:
                proc.wait(timeout=2)
            except Exception:  # noqa: BLE001
                pass
        raise subprocess.TimeoutExpired(cmd, timeout, output=exc.output, stderr=exc.stderr) from exc
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)
