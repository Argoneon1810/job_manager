"""Python 3 표준 라이브러리 기반 아카이브(.zip) 및 웹 저장물(.mht/.mhtml) 추출기."""
from __future__ import annotations

from contextlib import contextmanager
import email
import email.policy
import io
import json
import os
import stat
import struct
import tempfile
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterator

from .contracts import (
    MAX_EXTRACT_BYTES,
    MAX_EXTRACT_FILES,
    MAX_ZIP_DEPTH,
    STREAM_CHUNK_BYTES,
    ExtractResult,
    ExtractSecurityError,
    ToolStatus,
    validated_temp_root,
)

_MANUAL_NESTED_HINT = (
    "originals/ 안에 직접 풀지 말고 저장소 바깥에서 바깥 .zip만 1회 풀어 필요한 파일이나 내부 .zip을 originals/에 등록하세요."
)


class _FileSlice(io.RawIOBase):
    """ZIP_STORED 중첩 .zip을 디스크 해제 없이 오프셋·길이로 직접 읽는 읽기 전용 슬라이스."""

    def __init__(self, path: Path, offset: int, size: int) -> None:
        self._fp = open(path, "rb")
        self._offset = offset
        self._size = size
        self._pos = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        if whence == io.SEEK_SET:
            new_pos = offset
        elif whence == io.SEEK_CUR:
            new_pos = self._pos + offset
        elif whence == io.SEEK_END:
            new_pos = self._size + offset
        else:
            raise ValueError(f"unsupported whence: {whence}")
        if new_pos < 0:
            raise ValueError("negative seek position")
        self._pos = new_pos
        return self._pos

    def tell(self) -> int:
        return self._pos

    def readinto(self, b: bytearray | memoryview) -> int:
        if self._pos >= self._size:
            return 0
        want = min(len(b), self._size - self._pos)
        self._fp.seek(self._offset + self._pos)
        data = self._fp.read(want)
        n = len(data)
        b[:n] = data
        self._pos += n
        return n

    def close(self) -> None:
        if not self.closed:
            self._fp.close()
        super().close()


def _decode_zip_name(info: zipfile.ZipInfo) -> tuple[str, bool]:
    """UTF-8 플래그가 꺼진 한국어 Windows ZIP 파일명을 UTF-8 → CP949 순으로 복원한다."""
    raw_name = info.filename
    if info.flag_bits & 0x800:
        return raw_name, False
    try:
        raw_bytes = raw_name.encode("cp437")
    except UnicodeEncodeError:
        return raw_name, False
    for enc in ("utf-8", "cp949"):
        try:
            return raw_bytes.decode(enc), False
        except UnicodeDecodeError:
            continue
    return raw_name, True


def _validate_rel_posix(name: str) -> str:
    """Zip Slip(절대 경로·..·드라이브 문자)을 차단하고 정규화된 POSIX 상대 경로를 반환한다."""
    norm = name.replace("\\", "/")
    if norm.startswith("/") or norm.startswith("~") or (len(norm) >= 2 and norm[1] == ":"):
        raise ExtractSecurityError(f"절대 경로 ZIP 엔트리를 차단했습니다: {name}")
    parts = [p for p in norm.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ExtractSecurityError(f"상위 경로 탈출(Zip Slip) 엔트리를 차단했습니다: {name}")
    return "/".join(parts)


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return stat.S_ISLNK(mode)


def _stored_data_offset(zip_path: Path, info: zipfile.ZipInfo) -> int:
    with open(zip_path, "rb") as fp:
        fp.seek(info.header_offset)
        header = fp.read(30)
        if len(header) < 30 or header[:4] != b"PK\x03\x04":
            raise ExtractSecurityError(f"유효하지 않은 ZIP 로컬 헤더입니다: {info.filename}")
        fname_len, extra_len = struct.unpack("<HH", header[26:30])
        return info.header_offset + 30 + fname_len + extra_len


@contextmanager
def _open_nested_zip(
    outer_zf: zipfile.ZipFile,
    outer_path: Path,
    info: zipfile.ZipInfo,
    repo_root: Path,
    warnings: list[str],
    vpath: str,
) -> Iterator[zipfile.ZipFile | None]:
    if info.compress_type == zipfile.ZIP_STORED:
        offset = _stored_data_offset(outer_path, info)
        slice_io = io.BufferedReader(_FileSlice(outer_path, offset, info.file_size))
        try:
            with zipfile.ZipFile(slice_io, "r") as nested:
                yield nested
        finally:
            slice_io.close()
        return

    if info.file_size > MAX_EXTRACT_BYTES:
        warnings.append(
            f"200MB를 초과하는 압축 중첩 .zip({vpath})은 자동 해제하지 않았습니다. {_MANUAL_NESTED_HINT}"
        )
        yield None
        return

    temp_root = validated_temp_root(repo_root)
    spool_path: Path | None = None
    try:
        fd, raw_path = tempfile.mkstemp(prefix="job-manager-spool-", suffix=".zip", dir=str(temp_root))
        spool_path = Path(raw_path)
        written = 0
        with os.fdopen(fd, "wb") as out_fp, outer_zf.open(info, "r") as src:
            while True:
                chunk = src.read(STREAM_CHUNK_BYTES)
                if not chunk:
                    break
                written += len(chunk)
                if written > MAX_EXTRACT_BYTES:
                    warnings.append(
                        f"실제 해제 크기가 200MB를 초과한 압축 중첩 .zip({vpath})을 건너뛰었습니다. {_MANUAL_NESTED_HINT}"
                    )
                    yield None
                    return
                out_fp.write(chunk)
        with zipfile.ZipFile(spool_path, "r") as nested:
            yield nested
    finally:
        if spool_path and spool_path.exists():
            try:
                spool_path.unlink()
            except OSError:
                pass


def _matches_filter(vpath: str, entries_filter: list[str] | None, exts_filter: set[str] | None) -> bool:
    if entries_filter:
        matched_entry = any(
            vpath == pat or (pat.endswith("/") and vpath.startswith(pat))
            for pat in entries_filter
        )
        if not matched_entry:
            return False
    if exts_filter:
        leaf = vpath.split("!/")[-1]
        if Path(leaf).suffix.lower() not in exts_filter:
            return False
    return True


def _stream_extract_member(
    zf: zipfile.ZipFile,
    info: zipfile.ZipInfo,
    dest: Path,
    budget_state: dict[str, int],
) -> int:
    if info.file_size > MAX_EXTRACT_BYTES - budget_state["bytes"]:
        raise ExtractSecurityError("ZIP 누적 해제 크기 상한(200MB)을 초과했습니다.")
    budget_state["files"] += 1
    if budget_state["files"] > MAX_EXTRACT_FILES:
        raise ExtractSecurityError(f"ZIP 누적 해제 파일 수 상한({MAX_EXTRACT_FILES}개)을 초과했습니다.")

    dest.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with zf.open(info, "r") as src, open(dest, "wb") as dst:
        while True:
            chunk = src.read(STREAM_CHUNK_BYTES)
            if not chunk:
                break
            written += len(chunk)
            budget_state["bytes"] += len(chunk)
            if budget_state["bytes"] > MAX_EXTRACT_BYTES:
                raise ExtractSecurityError("ZIP 실제 스트림 해제 크기가 상한(200MB)을 초과했습니다.")
            dst.write(chunk)
    return written


class ZipExtractor:
    name = "builtin_archive"
    extensions = (".zip",)

    def check_available(self, mode: str, locator: Any) -> tuple[bool, list[ToolStatus]]:
        return True, []

    def inspect(self, input_path: Path, locator: Any, repo_root: Path | None = None) -> dict[str, Any]:
        root = repo_root or Path(__file__).resolve().parent.parent.parent
        entries_out: list[dict[str, Any]] = []
        warnings: list[str] = []
        ext_summary: dict[str, int] = {}
        total_size = 0

        with zipfile.ZipFile(input_path, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                decoded, enc_warn = _decode_zip_name(info)
                if enc_warn:
                    warnings.append(f"파일명 인코딩 복원 실패(원명 유지): {decoded}")
                rel = _validate_rel_posix(decoded)
                if not rel:
                    continue
                if rel.lower().endswith(".zip"):
                    with _open_nested_zip(zf, input_path, info, root, warnings, rel) as nested:
                        if nested is None:
                            entries_out.append({
                                "vpath": rel,
                                "size": info.file_size,
                                "compressed_size": info.compress_size,
                                "depth": 1,
                            })
                            ext_summary[".zip"] = ext_summary.get(".zip", 0) + 1
                            total_size += info.file_size
                            continue
                        for ninfo in nested.infolist():
                            if ninfo.is_dir():
                                continue
                            ndec, nwarn = _decode_zip_name(ninfo)
                            if nwarn:
                                warnings.append(f"중첩 파일명 인코딩 복원 실패(원명 유지): {rel}!/{ndec}")
                            nrel = _validate_rel_posix(ndec)
                            if not nrel:
                                continue
                            vpath = f"{rel}!/{nrel}"
                            if nrel.lower().endswith(".zip"):
                                warnings.append(
                                    f"깊이 {MAX_ZIP_DEPTH} 초과 중첩 .zip은 해제하지 않고 목록만 보고합니다: {vpath}"
                                )
                            entries_out.append({
                                "vpath": vpath,
                                "size": ninfo.file_size,
                                "compressed_size": ninfo.compress_size,
                                "depth": 2,
                            })
                            suf = Path(nrel).suffix.lower() or "(none)"
                            ext_summary[suf] = ext_summary.get(suf, 0) + 1
                            total_size += ninfo.file_size
                else:
                    entries_out.append({
                        "vpath": rel,
                        "size": info.file_size,
                        "compressed_size": info.compress_size,
                        "depth": 1,
                    })
                    suf = Path(rel).suffix.lower() or "(none)"
                    ext_summary[suf] = ext_summary.get(suf, 0) + 1
                    total_size += info.file_size

        return {
            "input_path": str(input_path),
            "format": ".zip",
            "supported": True,
            "adapter": self.name,
            "available": True,
            "missing_tools": [],
            "entries": entries_out,
            "total_size": total_size,
            "ext_summary": ext_summary,
            "warnings": warnings,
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
        root = repo_root or Path(__file__).resolve().parent.parent.parent
        warnings: list[str] = []
        if mode in ("visual", "both"):
            warnings.append(".zip 포맷은 시각 변환을 지원하지 않아 아카이브만 추출했습니다.")

        unzip_root = out_dir / "unzipped"
        unzip_root.mkdir(parents=True, exist_ok=True)
        manifest_entries: list[dict[str, Any]] = []
        budget = {"bytes": 0, "files": 0}
        has_filter = bool(entries or exts)
        extracted_count = 0

        try:
            with zipfile.ZipFile(input_path, "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    if _is_symlink(info):
                        raise ExtractSecurityError(f"심볼릭 링크 ZIP 엔트리를 차단했습니다: {info.filename}")
                    decoded, enc_warn = _decode_zip_name(info)
                    if enc_warn:
                        warnings.append(f"파일명 인코딩 복원 실패(원명 유지): {decoded}")
                    rel = _validate_rel_posix(decoded)
                    if not rel:
                        continue

                    if rel.lower().endswith(".zip"):
                        with _open_nested_zip(zf, input_path, info, root, warnings, rel) as nested:
                            if nested is None:
                                manifest_entries.append({
                                    "vpath": rel,
                                    "size": info.file_size,
                                    "compressed_size": info.compress_size,
                                    "depth": 1,
                                    "extracted": False,
                                    "out_path": None,
                                })
                                continue
                            nested_folder = f"{rel}__unzipped"
                            for ninfo in nested.infolist():
                                if ninfo.is_dir():
                                    continue
                                if _is_symlink(ninfo):
                                    raise ExtractSecurityError(
                                        f"중첩 ZIP의 심볼릭 링크 엔트리를 차단했습니다: {rel}!/{ninfo.filename}"
                                    )
                                ndec, nwarn = _decode_zip_name(ninfo)
                                if nwarn:
                                    warnings.append(f"중첩 파일명 인코딩 복원 실패(원명 유지): {rel}!/{ndec}")
                                nrel = _validate_rel_posix(ndec)
                                if not nrel:
                                    continue
                                vpath = f"{rel}!/{nrel}"
                                if nrel.lower().endswith(".zip"):
                                    warnings.append(
                                        f"깊이 {MAX_ZIP_DEPTH} 초과 중첩 .zip은 해제하지 않고 목록만 보고합니다: {vpath}"
                                    )
                                    manifest_entries.append({
                                        "vpath": vpath,
                                        "size": ninfo.file_size,
                                        "compressed_size": ninfo.compress_size,
                                        "depth": 2,
                                        "extracted": False,
                                        "out_path": None,
                                    })
                                    continue
                                should_extract = _matches_filter(vpath, entries, exts) if has_filter else True
                                out_rel = f"unzipped/{nested_folder}/{nrel}"
                                if should_extract:
                                    dest = (out_dir / out_rel).resolve()
                                    dest.relative_to(unzip_root.resolve())
                                    _stream_extract_member(nested, ninfo, dest, budget)
                                    extracted_count += 1
                                manifest_entries.append({
                                    "vpath": vpath,
                                    "size": ninfo.file_size,
                                    "compressed_size": ninfo.compress_size,
                                    "depth": 2,
                                    "extracted": should_extract,
                                    "out_path": out_rel if should_extract else None,
                                })
                    else:
                        should_extract = _matches_filter(rel, entries, exts) if has_filter else True
                        out_rel = f"unzipped/{rel}"
                        if should_extract:
                            dest = (out_dir / out_rel).resolve()
                            dest.relative_to(unzip_root.resolve())
                            _stream_extract_member(zf, info, dest, budget)
                            extracted_count += 1
                        manifest_entries.append({
                            "vpath": rel,
                            "size": info.file_size,
                            "compressed_size": info.compress_size,
                            "depth": 1,
                            "extracted": should_extract,
                            "out_path": out_rel if should_extract else None,
                        })
        except (zipfile.BadZipFile, ExtractSecurityError, ValueError) as exc:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=".zip",
                adapter=self.name,
                summary=f".zip 추출 실패: {exc}",
                warnings=warnings,
            )
        except OSError as exc:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=".zip",
                adapter=self.name,
                summary=(
                    f".zip 디스크 쓰기 실패(Windows 경로 길이 MAX_PATH 초과일 수 있음 — "
                    f"--entry 선택 추출 또는 짧은 경로 수동 해제 권장): {exc}"
                ),
                warnings=warnings,
            )

        if has_filter and extracted_count == 0:
            warnings.append("필터와 일치하는 엔트리가 0건입니다.")

        manifest = {
            "source": str(input_path),
            "max_depth": MAX_ZIP_DEPTH,
            "entries": manifest_entries,
        }
        manifest_path = out_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=".zip",
            adapter=self.name,
            out_dir=str(out_dir),
            artifacts=[
                {"kind": "manifest", "path": str(manifest_path)},
                {"kind": "directory", "path": str(unzip_root)},
            ],
            summary=f"총 {len(manifest_entries)}건 중 {extracted_count}건 추출 완료 ({budget['bytes']} bytes)",
            warnings=warnings,
        )


class _HtmlTextStripper(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._skip = False
        self._chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in ("script", "style"):
            self._skip = True

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip = False
        elif t in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6"):
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._chunks.append(data)

    def get_text(self) -> str:
        lines = [line.strip() for line in "".join(self._chunks).splitlines()]
        return "\n".join(line for line in lines if line)


class MhtExtractor:
    name = "builtin_archive"
    extensions = (".mht", ".mhtml")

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
        if mode in ("visual", "both"):
            warnings.append(f"{ext} 포맷은 시각 변환을 지원하지 않아 텍스트/HTML만 추출했습니다.")

        try:
            if input_path.stat().st_size > MAX_EXTRACT_BYTES:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=ext,
                    adapter=self.name,
                    summary=f"{ext} 입력 크기가 상한({MAX_EXTRACT_BYTES // (1024 * 1024)}MB)을 초과했습니다.",
                    warnings=warnings,
                )
            raw_bytes = input_path.read_bytes()
            msg = email.message_from_bytes(raw_bytes, policy=email.policy.default)
        except OSError as exc:
            return ExtractResult(
                status="error",
                input_path=str(input_path),
                format=ext,
                adapter=self.name,
                summary=f"{ext} 읽기 실패: {exc}",
                warnings=warnings,
            )

        artifacts: list[dict[str, str]] = []
        text_blocks: list[str] = []
        skipped_types: dict[str, int] = {}
        part_count = 0
        total_bytes = 0
        html_idx = 0

        for part in msg.walk():
            if part.is_multipart():
                continue
            part_count += 1
            if part_count > MAX_EXTRACT_FILES:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=ext,
                    adapter=self.name,
                    summary=f"{ext} 파트 수 상한({MAX_EXTRACT_FILES}개)을 초과했습니다.",
                    warnings=warnings,
                )
            ctype = part.get_content_type().lower()
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            total_bytes += len(payload)
            if total_bytes > MAX_EXTRACT_BYTES:
                return ExtractResult(
                    status="error",
                    input_path=str(input_path),
                    format=ext,
                    adapter=self.name,
                    summary=f"{ext} 총 크기 상한(200MB)을 초과했습니다.",
                    warnings=warnings,
                )
            charset = part.get_content_charset() or "utf-8"

            def _safe_decode(data: bytes, enc: str) -> str:
                try:
                    return data.decode(enc, errors="replace")
                except LookupError:
                    warnings.append(f"알 수 없는 문자셋({enc})을 utf-8로 대체해 디코딩했습니다.")
                    return data.decode("utf-8", errors="replace")

            if ctype == "text/html":
                html_idx += 1
                html_text = _safe_decode(payload, charset)
                html_file = out_dir / f"part_{html_idx:02d}.html"
                html_file.write_text(html_text, encoding="utf-8", newline="\n")
                artifacts.append({"kind": "html", "path": str(html_file)})
                stripper = _HtmlTextStripper()
                stripper.feed(html_text)
                stripped = stripper.get_text()
                if stripped:
                    text_blocks.append(stripped)
            elif ctype == "text/plain":
                plain = _safe_decode(payload, charset).strip()
                if plain:
                    text_blocks.append(plain)
            else:
                skipped_types[ctype] = skipped_types.get(ctype, 0) + 1

        if skipped_types:
            total_skip = sum(skipped_types.values())
            summary_str = ", ".join(f"{k}:{v}" for k, v in sorted(skipped_types.items()))
            warnings.append(f"인라인 이미지·바이너리 파트 {total_skip}건을 건너뛰었습니다({summary_str}).")

        content = "\n\n".join(text_blocks).strip()
        content_path = out_dir / "content.txt"
        content_path.write_text(content + ("\n" if content else ""), encoding="utf-8", newline="\n")
        artifacts.insert(0, {"kind": "text", "path": str(content_path)})
        return ExtractResult(
            status="ok",
            input_path=str(input_path),
            format=ext,
            adapter=self.name,
            out_dir=str(out_dir),
            artifacts=artifacts,
            summary=f"텍스트 {len(content)}자, HTML 파트 {html_idx}건 추출 완료",
            warnings=warnings,
        )
