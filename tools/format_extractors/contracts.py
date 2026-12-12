"""공용 포맷 해독 툴 계층의 계약, 종료 코드, 경로 격리, 스트림 예산 유틸리티."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import os
import secrets
import shutil
import signal
import stat
import subprocess
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .user_config import CustomOutputSpec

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
VALID_TOOL_SOURCES = frozenset({"env", "path", "standard", "python", "custom", None})
AUTO_ARTIFACT_EXT_MAP: dict[str, str] = {
    ".txt": "text",
    ".md": "text",
    ".csv": "text",
    ".pdf": "pdf",
    ".json": "json",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".webp": "image",
    ".html": "html",
    ".htm": "html",
}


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
    """대상 경로(렉시컬 경로 또는 심볼릭 링크 해석 경로)가 repo_root 내부이면 True를 반환한다."""
    resolved_root = repo_root.resolve()
    lexical_root = Path(os.path.abspath(str(repo_root)))
    try:
        Path(os.path.abspath(str(path))).relative_to(lexical_root)
        return True
    except ValueError:
        pass
    try:
        path.resolve().relative_to(resolved_root)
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
    try:
        (temp_dir / TEMP_MARKER).write_text("job_manager_extract_temp\n", encoding="utf-8")
    except PermissionError:
        if os.name != "nt":
            raise
        # CPython 3.13+ Windows mkdtemp(0o700) strips inherited ACLs (e.g. sandbox tempWriteSid).
        shutil.rmtree(temp_dir, ignore_errors=True)
        for _ in range(16):
            candidate = temp_root / f"{TEMP_PREFIX}{secrets.token_hex(6)}"
            try:
                os.mkdir(candidate)
                temp_dir = candidate
                break
            except FileExistsError:
                continue
        else:
            raise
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


def _terminate_process_tree(proc: subprocess.Popen[Any]) -> None:
    """타임아웃·상한 초과 시 자식 프로세스 트리까지 강제 종료해 파이프 핸들 고아 대기를 막는다."""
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


def _join_stream_threads(
    proc: subprocess.Popen[Any],
    threads: list[threading.Thread],
) -> None:
    """리더 스레드 종료 및 파일·파이프 핸들 해제를 동기화 보장한다."""
    for th in threads:
        th.join(timeout=5)
    if any(th.is_alive() for th in threads):
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass
        for th in threads:
            if th.is_alive():
                th.join(timeout=2)


def run_cli_subprocess(
    cmd: list[str],
    timeout: int = CLI_TIMEOUT_SECONDS,
    cwd: Path | None = None,
    *,
    stdout_to_file: Path | None = None,
    max_stdout_bytes: int | None = None,
    max_stderr_bytes: int | None = None,
) -> subprocess.CompletedProcess[str]:
    """shell=False 리스트 인자와 프로세스 트리 타임아웃 종료로 외부 CLI를 안전하게 실행한다."""
    streaming = (
        stdout_to_file is not None
        or max_stdout_bytes is not None
        or max_stderr_bytes is not None
    )
    popen_kwargs: dict[str, Any] = {
        "shell": False,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "cwd": str(cwd) if cwd else None,
    }
    if not streaming:
        popen_kwargs["text"] = True
        popen_kwargs["encoding"] = "utf-8"
        popen_kwargs["errors"] = "replace"
    else:
        popen_kwargs["text"] = False

    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)
    if not streaming:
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

    stdout_chunks: list[bytes] = []
    stderr_chunks: list[bytes] = []
    overflow_exceeded = threading.Event()
    has_non_whitespace = [False]
    io_errors: list[BaseException] = []

    def _read_stdout() -> None:
        pipe = proc.stdout
        if pipe is None:
            return
        try:
            if stdout_to_file is not None:
                total = 0
                with open(stdout_to_file, "wb") as handle:
                    while True:
                        chunk = pipe.read(STREAM_CHUNK_BYTES)
                        if not chunk:
                            break
                        total += len(chunk)
                        if max_stdout_bytes is not None and total > max_stdout_bytes:
                            overflow_exceeded.set()
                            _terminate_process_tree(proc)
                            break
                        if not has_non_whitespace[0] and chunk.strip():
                            has_non_whitespace[0] = True
                        handle.write(chunk)
            else:
                kept = 0
                while True:
                    chunk = pipe.read(STREAM_CHUNK_BYTES)
                    if not chunk:
                        break
                    if max_stdout_bytes is None:
                        stdout_chunks.append(chunk)
                    elif kept < max_stdout_bytes:
                        take = min(len(chunk), max_stdout_bytes - kept)
                        stdout_chunks.append(chunk[:take])
                        kept += take
        except BaseException as exc:  # noqa: BLE001
            if not overflow_exceeded.is_set():
                io_errors.append(exc)
        finally:
            try:
                pipe.close()
            except OSError:
                pass

    def _read_stderr() -> None:
        pipe = proc.stderr
        if pipe is None:
            return
        kept = 0
        try:
            while True:
                chunk = pipe.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                if max_stderr_bytes is None:
                    stderr_chunks.append(chunk)
                elif kept < max_stderr_bytes:
                    take = min(len(chunk), max_stderr_bytes - kept)
                    stderr_chunks.append(chunk[:take])
                    kept += take
        except BaseException as exc:  # noqa: BLE001
            if not overflow_exceeded.is_set():
                io_errors.append(exc)
        finally:
            try:
                pipe.close()
            except OSError:
                pass

    t_out = threading.Thread(target=_read_stdout, daemon=True)
    t_err = threading.Thread(target=_read_stderr, daemon=True)
    t_out.start()
    t_err.start()

    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _terminate_process_tree(proc)
        _join_stream_threads(proc, [t_out, t_err])
        try:
            proc.wait(timeout=2)
        except Exception:  # noqa: BLE001
            pass
        if overflow_exceeded.is_set():
            raise ExtractSecurityError(
                f"표준 출력 스트리밍 크기가 상한({max_stdout_bytes} bytes)을 초과했습니다."
            ) from exc
        stderr_text = b"".join(stderr_chunks).decode("utf-8", errors="replace")
        stdout_text = "" if stdout_to_file is not None else b"".join(stdout_chunks).decode("utf-8", errors="replace")
        raise subprocess.TimeoutExpired(cmd, timeout, output=stdout_text, stderr=stderr_text) from exc

    if overflow_exceeded.is_set():
        _terminate_process_tree(proc)

    _join_stream_threads(proc, [t_out, t_err])
    if overflow_exceeded.is_set():
        _terminate_process_tree(proc)
        raise ExtractSecurityError(
            f"표준 출력 스트리밍 크기가 상한({max_stdout_bytes} bytes)을 초과했습니다."
        )
    if io_errors:
        raise io_errors[0]

    if stdout_to_file is not None and not has_non_whitespace[0]:
        try:
            stdout_to_file.unlink(missing_ok=True)
        except OSError:
            pass

    stdout_text = "" if stdout_to_file is not None else b"".join(stdout_chunks).decode("utf-8", errors="replace")
    stderr_text = b"".join(stderr_chunks).decode("utf-8", errors="replace")
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout_text, stderr_text)


def _is_windows_junction(path: Path) -> bool:
    """Windows 디렉터리 정션(Python 3.12+ isjunction / 3.11 이하 REPARSE_POINT) 여부를 판정한다."""
    if os.name != "nt":
        return False
    isjunction_fn = getattr(os.path, "isjunction", None)
    if callable(isjunction_fn):
        try:
            return bool(isjunction_fn(path))
        except OSError:
            return False
    try:
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
        return bool(attrs & reparse_flag)
    except OSError:
        return False


def _ensure_within_out_dir(entry: Path, out_root: Path) -> Path:
    """심볼릭 링크·Windows 정션·경로 탈출을 검사하고 통과한 절대 경로를 반환한다."""
    if entry.is_symlink() or _is_windows_junction(entry):
        raise ExtractSecurityError(f"출력 폴더에 심볼릭 링크 또는 정션이 감지되었습니다: {entry}")
    resolved = entry.resolve()
    try:
        resolved.relative_to(out_root)
    except ValueError as exc:
        raise ExtractSecurityError(f"출력 경로가 격리 폴더 밖을 가리킵니다: {entry}") from exc
    return resolved


def collect_safe_artifacts(
    out_dir: Path,
    outputs: list[CustomOutputSpec] | None = None,
    stdout_file: Path | None = None,
) -> list[dict[str, str]]:
    """출력 폴더의 탈출·정션·예산을 선검증한 뒤 안전한 산출물 목록을 수집한다."""
    out_root = out_dir.resolve()
    marker_resolved = (out_root / TEMP_MARKER).resolve()
    total_files = 0
    total_bytes = 0

    for dirpath, dirnames, filenames in os.walk(out_dir, followlinks=False):
        base = Path(dirpath)
        for dname in dirnames:
            _ensure_within_out_dir(base / dname, out_root)
        for fname in filenames:
            fpath = base / fname
            resolved = _ensure_within_out_dir(fpath, out_root)
            if resolved == marker_resolved:
                continue
            if resolved.is_file():
                total_files += 1
                if total_files > MAX_EXTRACT_FILES:
                    raise ExtractSecurityError(
                        f"추출 파일 수 상한({MAX_EXTRACT_FILES}건)을 초과했습니다."
                    )
                try:
                    total_bytes += resolved.stat().st_size
                except OSError:
                    continue
                if total_bytes > MAX_EXTRACT_BYTES:
                    raise ExtractSecurityError(
                        f"추출 용량 상한({MAX_EXTRACT_BYTES // (1024 * 1024)}MB)을 초과했습니다."
                    )

    marker_path = out_dir / TEMP_MARKER
    if not marker_path.exists():
        marker_path.write_text("job_manager_extract_temp\n", encoding="utf-8")

    artifacts: list[dict[str, str]] = []
    seen_paths: set[str] = set()

    def _add_artifact(kind: str, candidate: Path) -> None:
        resolved = candidate.resolve()
        if resolved == marker_resolved or not resolved.is_file():
            return
        key = str(resolved)
        if key in seen_paths:
            return
        seen_paths.add(key)
        artifacts.append({"kind": kind, "path": key})

    if outputs:
        for out_spec in outputs:
            for match in sorted(out_dir.glob(out_spec.glob)):
                _add_artifact(out_spec.kind, match)
    else:
        for match in sorted(out_dir.rglob("*")):
            if not match.is_file():
                continue
            kind = AUTO_ARTIFACT_EXT_MAP.get(match.suffix.lower())
            if kind is not None:
                _add_artifact(kind, match)

    if stdout_file is not None and stdout_file.is_file():
        try:
            if stdout_file.stat().st_size > 0:
                _add_artifact("text", stdout_file)
        except OSError:
            pass

    return artifacts
