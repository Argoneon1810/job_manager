"""tools/extract_source.py 및 format_extractors 단위 테스트 (표준 라이브러리 전용)."""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

import extract_source as es  # noqa: E402
from format_extractors import (  # noqa: E402
    EXIT_ERROR,
    EXIT_MISSING_TOOL,
    EXIT_OK,
    EXIT_USAGE,
    CustomAdapterSpec,
    ExtractorRegistry,
    ToolLocator,
    builtin_archive,
    builtin_office,
    contracts,
    load_user_config,
)


def _make_stub(directory: Path, name: str, py_body: str) -> Path:
    """OS별 가짜 CLI 스텁(Windows .cmd 래퍼 / POSIX 실행 스크립트)을 생성한다."""
    py_script = directory / f"{name}_impl.py"
    py_script.write_text(py_body, encoding="utf-8", newline="\n")
    if os.name == "nt":
        wrapper = directory / f"{name}.cmd"
        wrapper.write_text(
            f'@echo off\r\n"{sys.executable}" -X utf8 "{py_script}" %*\r\n',
            encoding="utf-8",
        )
        return wrapper
    wrapper = directory / name
    wrapper.write_text(
        f'#!/bin/sh\nexec "{sys.executable}" -X utf8 "{py_script}" "$@"\n',
        encoding="utf-8",
        newline="\n",
    )
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IXUSR)
    return wrapper


def _run_cli(argv: list[str], env_patch: dict[str, str | None] | None = None) -> tuple[int, str]:
    clean_env = {
        "JOB_MANAGER_RHWP": "",
        "JOB_MANAGER_AUTO_HWP": "",
        "JOB_MANAGER_PHOTOCRAFT_CLI": "",
        "JOB_MANAGER_WORDCRAFT_CLI": "",
        "JOB_MANAGER_PDFCRAFT_CLI": "",
        "JOB_MANAGER_SOFFICE": "",
        "JOB_MANAGER_EXTRACTORS_CONFIG": "",
    }
    if env_patch:
        for k, v in env_patch.items():
            clean_env[k] = "" if v is None else v
    out = io.StringIO()
    isolated_home = Path(tempfile.gettempdir()) / "jm-test-isolated-home-nonexistent"
    with mock.patch.dict(os.environ, clean_env, clear=False), \
         mock.patch("format_extractors.user_config.Path.home", return_value=isolated_home):
        with contextlib.redirect_stdout(out):
            code = es.main(argv)
    return code, out.getvalue()


class ExtractSourceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._work = Path(tempfile.mkdtemp(prefix="jm-test-work-"))
        self._created_temps: list[Path] = []

    def tearDown(self) -> None:
        for td in self._created_temps:
            if td.exists():
                shutil.rmtree(td, ignore_errors=True)
        shutil.rmtree(self._work, ignore_errors=True)

    def _track(self, payload: dict) -> Path | None:
        od = payload.get("out_dir")
        if od:
            p = Path(od)
            self._created_temps.append(p)
            return p
        return None

    # --- Builtin Office ---

    def test_docx_body_table_textbox_excludes_del_and_warns_media(self) -> None:
        docx = self._work / "sample.docx"
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body>"
            "<w:p><w:r><w:t>본문 문장</w:t></w:r>"
            "<w:del><w:r><w:delText>삭제된 이력</w:delText></w:r></w:del></w:p>"
            "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>표 셀 내용</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
            "<w:p><w:r><w:txbxContent><w:p><w:r><w:t>텍스트 상자</w:t></w:r></w:p></w:txbxContent></w:r></w:p>"
            "</w:body></w:document>"
        )
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr("word/document.xml", doc_xml)
            zf.writestr("word/header1.xml", '<w:hdr xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>머리글</w:t></w:r></w:p></w:hdr>')
            zf.writestr("word/media/image1.png", b"\x89PNG\r\n")

        code, out = _run_cli(["extract", str(docx), "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        text = Path(data["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("본문 문장", text)
        self.assertIn("표 셀 내용", text)
        self.assertIn("텍스트 상자", text)
        self.assertIn("머리글", text)
        self.assertNotIn("삭제된 이력", text)
        self.assertTrue(any("임베디드 미디어" in w for w in data["warnings"]))

    def test_pptx_slides_notes_and_media_warning(self) -> None:
        pptx = self._work / "deck.pptx"
        ns = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
        with zipfile.ZipFile(pptx, "w") as zf:
            zf.writestr("ppt/slides/slide2.xml", f"<p:sld {ns}><a:p><a:r><a:t>두번째 슬라이드</a:t></a:r></a:p></p:sld>")
            zf.writestr("ppt/slides/slide1.xml", f"<p:sld {ns}><a:p><a:r><a:t>첫번째 슬라이드</a:t></a:r></a:p></p:sld>")
            zf.writestr("ppt/notesSlides/notesSlide1.xml", f"<p:notes {ns}><a:p><a:r><a:t>발표자 메모</a:t></a:r></a:p></p:notes>")
            zf.writestr("ppt/media/diagram.png", b"PNG")

        code, out = _run_cli(["extract", str(pptx), "--mode", "visual", "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        text = Path(data["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertLess(text.index("첫번째 슬라이드"), text.index("두번째 슬라이드"))
        self.assertIn("발표자 메모", text)
        self.assertTrue(any("임베디드 미디어" in w for w in data["warnings"]))
        self.assertTrue(any("시각 변환" in w for w in data["warnings"]))

    def test_hwpx_builtin_fallback_without_cli(self) -> None:
        hwpx = self._work / "doc.hwpx"
        sec = '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"><hp:p><hp:t>한글 HWPX 본문</hp:t></hp:p></hs:sec>'
        with zipfile.ZipFile(hwpx, "w") as zf:
            zf.writestr("Contents/section0.xml", sec)

        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(["extract", str(hwpx), "--mode", "both", "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["adapter"], "builtin_office")
        text = Path(data["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("한글 HWPX 본문", text)
        self.assertTrue(any("PDF 없이" in w for w in data["warnings"]))

    def test_builtin_office_zip_bomb_stream_limit(self) -> None:
        docx = self._work / "big.docx"
        big_xml = '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>' + ("A" * 4096) + "</w:t></w:r></w:p></w:body></w:document>"
        with zipfile.ZipFile(docx, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("word/document.xml", big_xml)
        with mock.patch.object(builtin_office, "MAX_EXTRACT_BYTES", 512):
            code, out = _run_cli(["extract", str(docx), "--json"])
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])

    # --- Builtin Archive (.mht / .zip) ---

    def test_mht_fixed_filenames_ignores_mime_traversal_and_warns_binary(self) -> None:
        mht = self._work / "saved.mht"
        raw = (
            "From: noreply@example.com\r\n"
            "Subject: Test MHT\r\n"
            "MIME-Version: 1.0\r\n"
            'Content-Type: multipart/related; boundary="BOUND"\r\n'
            "\r\n"
            "--BOUND\r\n"
            "Content-Type: text/html; charset=utf-8\r\n"
            "Content-Location: ../../../evil.html\r\n"
            "\r\n"
            "<html><body><h1>제목</h1><script>bad()</script><p>본문 텍스트</p></body></html>\r\n"
            "--BOUND\r\n"
            "Content-Type: image/png\r\n"
            "Content-Transfer-Encoding: base64\r\n"
            "\r\n"
            "iVBORw0KGgo=\r\n"
            "--BOUND--\r\n"
        )
        mht.write_bytes(raw.encode("utf-8"))
        code, out = _run_cli(["extract", str(mht), "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        out_dir = self._track(data)
        assert out_dir is not None
        html_arts = [a for a in data["artifacts"] if a["kind"] == "html"]
        self.assertEqual(len(html_arts), 1)
        self.assertEqual(Path(html_arts[0]["path"]).name, "part_01.html")
        text = Path(data["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("본문 텍스트", text)
        self.assertNotIn("bad()", text)
        self.assertTrue(any("인라인 이미지·바이너리 파트 1건" in w for w in data["warnings"]))

    def test_mht_size_limit_exceeded_returns_error(self) -> None:
        mht = self._work / "large.mht"
        raw = (
            "From: noreply@example.com\r\n"
            "MIME-Version: 1.0\r\n"
            "Content-Type: text/plain; charset=utf-8\r\n\r\n"
            + ("X" * 2048)
        )
        mht.write_bytes(raw.encode("utf-8"))
        with mock.patch.object(builtin_archive, "MAX_EXTRACT_BYTES", 512):
            code, out = _run_cli(["extract", str(mht), "--json"])
        self.assertEqual(code, EXIT_ERROR)
        self.assertIsNone(json.loads(out)["out_dir"])

    def test_zip_inspect_and_extract_basic(self) -> None:
        zpath = self._work / "basic.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("notes/readme.md", "안녕 마크다운")
            zf.writestr("data.txt", "텍스트")

        code, out = _run_cli(["inspect", str(zpath), "--json"])
        self.assertEqual(code, EXIT_OK)
        info = json.loads(out)
        self.assertEqual(len(info["entries"]), 2)
        self.assertEqual(info["ext_summary"][".md"], 1)
        self.assertGreater(info["total_size"], 0)

        code, out = _run_cli(["extract", str(zpath), "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        out_dir = self._track(data)
        assert out_dir is not None
        kinds = [a["kind"] for a in data["artifacts"]]
        self.assertEqual(kinds, ["manifest", "directory"])
        self.assertTrue((out_dir / "unzipped" / "notes" / "readme.md").is_file())

    def test_zip_cp949_korean_filename_recovery(self) -> None:
        zpath = self._work / "kr_cp949.zip"
        kr_name = "이력서_요약.txt"
        cp949_bytes = kr_name.encode("cp949")
        placeholder = b"a" * len(cp949_bytes)
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr(placeholder.decode("ascii"), "한글 본문".encode("utf-8"))
        # ASCII 플레이스홀더를 실제 한국 Windows ZIP과 동일한 CP949 바이트(UTF-8 플래그 0)로 치환
        raw_zip = zpath.read_bytes().replace(placeholder, cp949_bytes)
        zpath.write_bytes(raw_zip)

        code, out = _run_cli(["inspect", str(zpath), "--json"])
        self.assertEqual(code, EXIT_OK)
        info = json.loads(out)
        self.assertEqual(info["entries"][0]["vpath"], kr_name)

        code, out = _run_cli(["extract", str(zpath), "--entry", kr_name, "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        out_dir = self._track(data)
        assert out_dir is not None
        self.assertTrue((out_dir / "unzipped" / kr_name).is_file())

    def test_zip_nested_stored_slice_and_selective_and_filter(self) -> None:
        inner_buf = io.BytesIO()
        with zipfile.ZipFile(inner_buf, "w", compression=zipfile.ZIP_DEFLATED) as izf:
            izf.writestr("pages/profile.md", "노션 프로필")
            izf.writestr("pages/photo.png", b"IMGDATA")
            izf.writestr("other/ignore.md", "제외됨")
        outer = self._work / "notion_export.zip"
        with zipfile.ZipFile(outer, "w", compression=zipfile.ZIP_STORED) as ozf:
            ozf.writestr("ExportBlock-Part-1.zip", inner_buf.getvalue())

        code, out = _run_cli([
            "extract", str(outer),
            "--entry", "ExportBlock-Part-1.zip!/pages/",
            "--ext", "MD,.txt",
            "--json",
        ])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        out_dir = self._track(data)
        assert out_dir is not None
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        extracted = [e for e in manifest["entries"] if e["extracted"]]
        self.assertEqual(len(extracted), 1)
        self.assertEqual(extracted[0]["vpath"], "ExportBlock-Part-1.zip!/pages/profile.md")
        self.assertIn("ExportBlock-Part-1.zip__unzipped", extracted[0]["out_path"])
        self.assertFalse((out_dir / "unzipped" / "ExportBlock-Part-1.zip").exists())
        self.assertEqual(
            (out_dir / extracted[0]["out_path"]).read_text(encoding="utf-8"),
            "노션 프로필",
        )

    def test_zip_nested_deflated_spooling_and_depth_3_skip(self) -> None:
        lvl3 = io.BytesIO()
        with zipfile.ZipFile(lvl3, "w") as z3:
            z3.writestr("deep.txt", "깊음")
        lvl2 = io.BytesIO()
        with zipfile.ZipFile(lvl2, "w", compression=zipfile.ZIP_DEFLATED) as z2:
            z2.writestr("ok.md", "2단 본문")
            z2.writestr("level3.zip", lvl3.getvalue())
        outer = self._work / "nested_deflated.zip"
        with zipfile.ZipFile(outer, "w", compression=zipfile.ZIP_DEFLATED) as z1:
            z1.writestr("inner.zip", lvl2.getvalue())

        code, out = _run_cli(["extract", str(outer), "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        out_dir = self._track(data)
        assert out_dir is not None
        self.assertTrue(any("깊이 2 초과" in w for w in data["warnings"]))
        manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        by_vpath = {e["vpath"]: e for e in manifest["entries"]}
        self.assertTrue(by_vpath["inner.zip!/ok.md"]["extracted"])
        self.assertFalse(by_vpath["inner.zip!/level3.zip"]["extracted"])

    def test_zip_nested_deflated_over_limit_skips_with_warning(self) -> None:
        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w", compression=zipfile.ZIP_STORED) as izf:
            izf.writestr("huge.bin", b"X" * 1024)
        outer = self._work / "huge_nested.zip"
        with zipfile.ZipFile(outer, "w", compression=zipfile.ZIP_DEFLATED) as ozf:
            ozf.writestr("inner.zip", inner.getvalue())

        with mock.patch.object(builtin_archive, "MAX_EXTRACT_BYTES", 256):
            code, out = _run_cli(["extract", str(outer), "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertTrue(any("originals/ 안에 직접 풀지 말고" in w for w in data["warnings"]))

    def test_zip_filter_zero_matches_exit_0_with_warning(self) -> None:
        zpath = self._work / "zero.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("a.txt", "hello")
        code, out = _run_cli(["extract", str(zpath), "--ext", ".pdf", "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertTrue(any("0건" in w for w in data["warnings"]))

    def test_non_zip_entry_ext_rejected_exit_2(self) -> None:
        docx = self._work / "plain.docx"
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr("word/document.xml", "<w:document/>")
        code, _ = _run_cli(["extract", str(docx), "--ext", ".xml", "--json"])
        self.assertEqual(code, EXIT_USAGE)

    def test_zip_slip_blocked_exit_1_and_self_cleaned(self) -> None:
        zpath = self._work / "slip.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("../escape.txt", "evil")
        code, out = _run_cli(["extract", str(zpath), "--json"])
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])

    def test_zip_symlink_blocked_exit_1(self) -> None:
        zpath = self._work / "sym.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zi = zipfile.ZipInfo("link.txt")
            zi.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(zi, "/etc/passwd")
        code, out = _run_cli(["extract", str(zpath), "--json"])
        self.assertEqual(code, EXIT_ERROR)
        self.assertIsNone(json.loads(out)["out_dir"])

    def test_zip_stream_budget_exceeded_exit_1(self) -> None:
        zpath = self._work / "budget.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("a.txt", "B" * 2048)
        with mock.patch.object(builtin_archive, "MAX_EXTRACT_BYTES", 512):
            code, out = _run_cli(["extract", str(zpath), "--json"])
        self.assertEqual(code, EXIT_ERROR)
        self.assertIsNone(json.loads(out)["out_dir"])

    # --- External CLI Stubs ---

    def test_rhwp_stub_both_success_and_pdf_partial_warning(self) -> None:
        hwp = self._work / "resume.hwp"
        hwp.write_bytes(b"FAKEHWP")
        stub = _make_stub(
            self._work,
            "rhwp",
            """
import json, pathlib, sys
cmd = sys.argv[1]
if cmd == "export-text":
    print(json.dumps({"pages": [{"text": "이력서 본문 1쪽"}, {"text": "2쪽 내용"}]}))
elif cmd == "export-pdf":
    out = pathlib.Path(sys.argv[sys.argv.index("-o") + 1])
    out.write_bytes(b"%PDF-1.4")
    print(json.dumps({"ok": True}))
""",
        )
        code, out = _run_cli(
            ["extract", str(hwp), "--mode", "both", "--json"],
            {"JOB_MANAGER_RHWP": str(stub)},
        )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual({a["kind"] for a in data["artifacts"]}, {"text", "pdf"})
        text = Path([a["path"] for a in data["artifacts"] if a["kind"] == "text"][0]).read_text(encoding="utf-8")
        self.assertIn("이력서 본문 1쪽", text)

        fail_pdf_stub = _make_stub(
            self._work,
            "rhwp_nopdf",
            """
import json, sys
if sys.argv[1] == "export-text":
    print(json.dumps({"pages": [{"text": "텍스트만 성공"}]}))
else:
    sys.stderr.write("pdf feature missing")
    sys.exit(1)
""",
        )
        code, out = _run_cli(
            ["extract", str(hwp), "--mode", "both", "--json"],
            {"JOB_MANAGER_RHWP": str(fail_pdf_stub)},
        )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual([a["kind"] for a in data["artifacts"]], ["text"])
        self.assertTrue(any("PDF 미생성" in w for w in data["warnings"]))

    def test_rhwp_fail_falls_back_to_auto_hwp(self) -> None:
        hwp = self._work / "fb.hwp"
        hwp.write_bytes(b"FAKEHWP")
        bad_rhwp = _make_stub(self._work, "bad_rhwp", "import sys; sys.stderr.write('boom'); sys.exit(1)\n")
        good_auto = _make_stub(self._work, "good_auto", "print('오토 한글 본문')\n")
        code, out = _run_cli(
            ["extract", str(hwp), "--json"],
            {"JOB_MANAGER_RHWP": str(bad_rhwp), "JOB_MANAGER_AUTO_HWP": str(good_auto)},
        )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["adapter"], "cli_hwp:auto-hwp")
        self.assertTrue(any("auto-hwp 폴백" in w for w in data["warnings"]))

    def test_hwpx_cli_failure_chain_fallback_and_visual_missing_no_tempdir(self) -> None:
        hwpx = self._work / "sample.hwpx"
        with zipfile.ZipFile(hwpx, "w") as zf:
            zf.writestr("Contents/section0.xml", '<s xmlns:hp="x"><hp:p><hp:t>내장 폴백 성공</hp:t></hp:p></s>')
        bad_rhwp = _make_stub(self._work, "bad_rhwp2", "import sys; sys.stderr.write('err'); sys.exit(1)\n")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(
                ["extract", str(hwpx), "--mode", "auto", "--json"],
                {"JOB_MANAGER_RHWP": str(bad_rhwp)},
            )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["adapter"], "builtin_office")
        self.assertTrue(any("폴백" in w for w in data["warnings"]))

        before = set(contracts.find_stale_temp_dirs(es.REPO_ROOT))
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(["extract", str(hwpx), "--mode", "visual", "--json"])
        after = set(contracts.find_stale_temp_dirs(es.REPO_ROOT))
        self.assertEqual(code, EXIT_MISSING_TOOL)
        self.assertIsNone(json.loads(out)["out_dir"])
        self.assertEqual(before, after)

    def test_photocraft_stub_info_and_convert(self) -> None:
        psd = self._work / "portfolio.psd"
        psd.write_bytes(b"8BPS")
        stub = _make_stub(
            self._work,
            "photocraft_stub",
            """
import json, pathlib, sys
if sys.argv[1] == "info":
    assert "--detail" in sys.argv and "--compact" in sys.argv
    print(json.dumps({"width": 1920, "height": 1080, "layers": [{"name": "Title", "text": "포트폴리오"}]}))
elif sys.argv[1] == "convert":
    pathlib.Path(sys.argv[3]).write_bytes(b"PNGDATA")
""",
        )
        code, out = _run_cli(
            ["extract", str(psd), "--mode", "auto", "--json"],
            {"JOB_MANAGER_PHOTOCRAFT_CLI": str(stub)},
        )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual({a["kind"] for a in data["artifacts"]}, {"json", "image"})

    def test_soffice_stub_isolated_profile_uri_and_missing_pdf_fails(self) -> None:
        doc = self._work / "양식.doc"
        doc.write_bytes(b"OLE2")
        good = _make_stub(
            self._work,
            "soffice_good",
            """
import pathlib, sys
assert any(a.startswith("-env:UserInstallation=file://") for a in sys.argv)
outdir = pathlib.Path(sys.argv[sys.argv.index("--outdir") + 1])
inp = pathlib.Path(sys.argv[-1])
(outdir / (inp.stem + ".pdf")).write_bytes(b"%PDF")
""",
        )
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]):
            code, out = _run_cli(
                ["extract", str(doc), "--mode", "text", "--json"],
                {"JOB_MANAGER_SOFFICE": str(good)},
            )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["artifacts"][0]["kind"], "pdf")
        self.assertTrue(any("PDF 변환만 지원" in w for w in data["warnings"]))

        silent_fail = _make_stub(self._work, "soffice_empty", "import sys; sys.exit(0)\n")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]):
            code, out = _run_cli(
                ["extract", str(doc), "--json"],
                {"JOB_MANAGER_SOFFICE": str(silent_fail)},
            )
        self.assertEqual(code, EXIT_ERROR)
        self.assertIsNone(json.loads(out)["out_dir"])

    def test_missing_tool_exit_3_and_timeout_exit_1(self) -> None:
        hwp = self._work / "none.hwp"
        hwp.write_bytes(b"HWP")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(["extract", str(hwp), "--json"])
        self.assertEqual(code, EXIT_MISSING_TOOL)
        data = json.loads(out)
        self.assertEqual(data["status"], "missing_tool")
        self.assertTrue(data["missing_tools"] and data["install_hints"] and data["manual_alternatives"])
        self.assertIsNone(data["out_dir"])

        stub = _make_stub(self._work, "rhwp_slow", "print('x')\n")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None), \
             mock.patch("format_extractors.cli_hwp.run_cli_subprocess", side_effect=subprocess.TimeoutExpired("rhwp", 60)):
            code, out = _run_cli(["extract", str(hwp), "--json"], {"JOB_MANAGER_RHWP": str(stub)})
        self.assertEqual(code, EXIT_ERROR)
        self.assertIsNone(json.loads(out)["out_dir"])

    # --- Locator & Isolation & Cleanup ---

    def test_tool_locator_priority_and_invalid_env_fallback(self) -> None:
        env_bin = self._work / "rhwp_env.bin"
        env_bin.write_text("x", encoding="utf-8")
        std_bin = self._work / "rhwp_std.bin"
        std_bin.write_text("x", encoding="utf-8")

        with mock.patch.dict(os.environ, {"JOB_MANAGER_RHWP": str(env_bin)}, clear=False):
            loc = ToolLocator()
            st = loc.find("rhwp")
            self.assertEqual(st.source, "env")
            self.assertEqual(st.path, str(env_bin.resolve()))

        with mock.patch.dict(os.environ, {"JOB_MANAGER_RHWP": str(self._work / "missing.exe")}, clear=False), \
             mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[std_bin]):
            loc = ToolLocator()
            st = loc.find("rhwp")
            self.assertEqual(st.source, "standard")
            self.assertTrue(any("JOB_MANAGER_RHWP" in w for w in loc.warnings))

    def test_tmpdir_inside_repo_blocked_on_extract_and_inspect(self) -> None:
        docx = self._work / "a.docx"
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr("word/document.xml", "<w:document/>")

        inner = io.BytesIO()
        with zipfile.ZipFile(inner, "w", compression=zipfile.ZIP_DEFLATED) as izf:
            izf.writestr("a.txt", "hello")
        nested_zip = self._work / "n.zip"
        with zipfile.ZipFile(nested_zip, "w", compression=zipfile.ZIP_DEFLATED) as ozf:
            ozf.writestr("inner.zip", inner.getvalue())

        for bad_tmp in (es.REPO_ROOT, es.REPO_ROOT / "originals", es.REPO_ROOT / "tmp_out"):
            with mock.patch("tempfile.gettempdir", return_value=str(bad_tmp)):
                code, _ = _run_cli(["extract", str(docx), "--json"])
                self.assertEqual(code, EXIT_USAGE)
                code_i, _ = _run_cli(["inspect", str(nested_zip), "--json"])
                self.assertEqual(code_i, EXIT_USAGE)

    def test_doctor_stale_temp_dirs_and_cleanup_three_factor_checks(self) -> None:
        temp_dir = contracts.create_extract_temp_dir(es.REPO_ROOT)
        self._created_temps.append(temp_dir)

        code, out = _run_cli(["doctor", "--json"])
        self.assertEqual(code, EXIT_OK)
        doc_data = json.loads(out)
        self.assertIn(str(temp_dir.resolve()), doc_data["stale_temp_dirs"])

        # 1) wrong prefix even with marker -> rejected
        wrong_prefix = Path(tempfile.mkdtemp(prefix="other-dir-"))
        self._created_temps.append(wrong_prefix)
        (wrong_prefix / contracts.TEMP_MARKER).write_text("x", encoding="utf-8")
        self.assertEqual(_run_cli(["cleanup", str(wrong_prefix), "--json"])[0], EXIT_USAGE)
        self.assertTrue(wrong_prefix.exists())

        # 2) right prefix without marker -> rejected
        no_marker = Path(tempfile.mkdtemp(prefix=contracts.TEMP_PREFIX))
        self._created_temps.append(no_marker)
        self.assertEqual(_run_cli(["cleanup", str(no_marker), "--json"])[0], EXIT_USAGE)
        self.assertTrue(no_marker.exists())

        # 3) inside repo even with prefix + marker -> rejected
        inside_repo = es.REPO_ROOT / f"{contracts.TEMP_PREFIX}fake-inside"
        inside_repo.mkdir(exist_ok=True)
        try:
            (inside_repo / contracts.TEMP_MARKER).write_text("x", encoding="utf-8")
            self.assertEqual(_run_cli(["cleanup", str(inside_repo), "--json"])[0], EXIT_USAGE)
            self.assertTrue(inside_repo.exists())
        finally:
            shutil.rmtree(inside_repo, ignore_errors=True)

        # 4) valid 3-factor target -> deleted
        self.assertEqual(_run_cli(["cleanup", str(temp_dir), "--json"])[0], EXIT_OK)
        self.assertFalse(temp_dir.exists())

    def test_inspect_and_extract_unsupported_ext(self) -> None:
        other = self._work / "file.xyz"
        other.write_text("hello", encoding="utf-8")
        code_i, out_i = _run_cli(["inspect", str(other), "--json"])
        self.assertEqual(code_i, EXIT_OK)
        info = json.loads(out_i)
        self.assertFalse(info["supported"])
        self.assertIsNone(info["adapter"])
        self.assertFalse(info["available"])

        code_e, _ = _run_cli(["extract", str(other), "--json"])
        self.assertEqual(code_e, EXIT_USAGE)

    def test_non_json_text_outputs(self) -> None:
        code_d, out_d = _run_cli(["doctor"])
        self.assertEqual(code_d, EXIT_OK)
        self.assertIn("[지원 포맷 가용성]", out_d)

        zpath = self._work / "t.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("a.md", "hello")
        code_i, out_i = _run_cli(["inspect", str(zpath)])
        self.assertEqual(code_i, EXIT_OK)
        self.assertIn("확장자 요약:", out_i)

    def test_auto_hwp_error_includes_feature_hint(self) -> None:
        hwp = self._work / "err.hwp"
        hwp.write_bytes(b"HWP")
        bad_auto = _make_stub(self._work, "bad_auto", "import sys; sys.stderr.write('unsupported hwp'); sys.exit(1)\n")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(["extract", str(hwp), "--json"], {"JOB_MANAGER_AUTO_HWP": str(bad_auto)})
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertIn("--features rhwp", data["summary"])

    def test_soffice_stages_input_copy_and_timeout_leaves_originals_clean(self) -> None:
        orig_dir = self._work / "orig_doc"
        orig_dir.mkdir()
        doc = orig_dir / "legacy.doc"
        doc.write_bytes(b"DOC")
        # Stub creates a LibreOffice-style lockfile beside the received input path, then hangs
        stub = _make_stub(
            self._work,
            "soffice_hang",
            (
                "import sys, time\n"
                "from pathlib import Path\n"
                "inp = Path(sys.argv[-1])\n"
                "(inp.parent / f'.~lock.{inp.name}#').write_text('lock', encoding='utf-8')\n"
                "time.sleep(5)\n"
            ),
        )
        orig_run = contracts.run_cli_subprocess
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.cli_legacy_doc.run_cli_subprocess", side_effect=lambda cmd: orig_run(cmd, timeout=1)):
            code, out = _run_cli(["extract", str(doc), "--json"], {"JOB_MANAGER_SOFFICE": str(stub)})
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertIn("타임아웃", data["summary"])
        # Originals directory must remain untouched (no .~lock.*# leaked)
        self.assertEqual([p.name for p in orig_dir.iterdir()], ["legacy.doc"])

    def test_inspect_corrupt_zip_returns_exit_error_without_traceback(self) -> None:
        bad = self._work / "corrupt.zip"
        bad.write_bytes(b"not a valid zip payload")
        code, out = _run_cli(["inspect", str(bad), "--json"])
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertEqual(data["status"], "error")

    def test_docx_doctype_entity_blocked(self) -> None:
        docx = self._work / "xxe.docx"
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY a "x">]>'
                '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>',
            )
        code, out = _run_cli(["extract", str(docx), "--json"])
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertIn("DTD", data["summary"])

    def test_mht_unknown_charset_falls_back_safely(self) -> None:
        mht = self._work / "bad_charset.mht"
        raw = (
            "From: <noreply@example.com>\r\n"
            "MIME-Version: 1.0\r\n"
            'Content-Type: multipart/related; boundary="B1"\r\n\r\n'
            "--B1\r\n"
            'Content-Type: text/plain; charset="no-such-charset-999"\r\n\r\n'
            "Fallback body text\r\n"
            "--B1--\r\n"
        )
        mht.write_bytes(raw.encode("utf-8"))
        code, out = _run_cli(["extract", str(mht), "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._created_temps.append(Path(data["out_dir"]))
        self.assertTrue(any("no-such-charset-999" in w for w in data["warnings"]))
        self.assertIn("Fallback body text", Path(data["artifacts"][0]["path"]).read_text(encoding="utf-8"))

    def test_standard_candidates_detect_photocraft_and_wordcraft_in_programfiles(self) -> None:
        fake_pf = self._work / "ProgramFilesFake"
        pc_dir = fake_pf / "PhotoCraft"
        wc_dir = fake_pf / "WordCraft"
        pc_dir.mkdir(parents=True)
        wc_dir.mkdir(parents=True)
        suffix = ".exe" if os.name == "nt" else ""
        pc_bin = pc_dir / f"photocraft-cli{suffix}"
        wc_bin = wc_dir / f"wordcraft-cli{suffix}"
        pc_bin.write_text("bin", encoding="utf-8")
        wc_bin.write_text("bin", encoding="utf-8")

        with mock.patch("os.name", "nt"), \
             mock.patch("shutil.which", return_value=None), \
             mock.patch.dict(
                 os.environ,
                 {
                     "JOB_MANAGER_PHOTOCRAFT_CLI": "",
                     "JOB_MANAGER_WORDCRAFT_CLI": "",
                     "PROGRAMFILES": str(fake_pf),
                     "PROGRAMFILES(X86)": "",
                 },
                 clear=False,
             ):
            # On POSIX hosts Path.is_file() works with fake_pf too, while os.name="nt" exercises Windows branch
            loc = ToolLocator()
            st_pc = loc.find("photocraft-cli")
            st_wc = loc.find("wordcraft-cli")
            if os.name == "nt":
                self.assertTrue(st_pc.available)
                self.assertEqual(st_pc.source, "standard")
                self.assertEqual(st_pc.path, str(pc_bin.resolve()))
                self.assertTrue(st_wc.available)
                self.assertEqual(st_wc.source, "standard")
                self.assertEqual(st_wc.path, str(wc_bin.resolve()))

    def test_wordcraft_cli_text_visual_both_and_partial_pdf_warning(self) -> None:
        doc = self._work / "resume.doc"
        doc.write_bytes(b"OLE2")
        wc_ok = _make_stub(
            self._work,
            "wordcraft_ok",
            """
import pathlib, sys
if sys.argv[1] == "text":
    print("구형 워드 본문 추출 완료")
elif sys.argv[1] == "convert":
    pathlib.Path(sys.argv[3]).write_bytes(b"%PDF-1.4")
""",
        )
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]):
            c_txt, o_txt = _run_cli(["extract", str(doc), "--mode", "auto", "--json"], {"JOB_MANAGER_WORDCRAFT_CLI": str(wc_ok)})
            c_vis, o_vis = _run_cli(["extract", str(doc), "--mode", "visual", "--json"], {"JOB_MANAGER_WORDCRAFT_CLI": str(wc_ok)})
            c_both, o_both = _run_cli(["extract", str(doc), "--mode", "both", "--json"], {"JOB_MANAGER_WORDCRAFT_CLI": str(wc_ok)})
        self.assertEqual((c_txt, c_vis, c_both), (EXIT_OK, EXIT_OK, EXIT_OK))
        d_txt, d_vis, d_both = json.loads(o_txt), json.loads(o_vis), json.loads(o_both)
        for d in (d_txt, d_vis, d_both):
            self._track(d)
        self.assertEqual(d_txt["adapter"], "cli_legacy_doc:wordcraft-cli")
        self.assertEqual([a["kind"] for a in d_txt["artifacts"]], ["text"])
        self.assertIn("구형 워드 본문", Path(d_txt["artifacts"][0]["path"]).read_text(encoding="utf-8"))
        self.assertEqual([a["kind"] for a in d_vis["artifacts"]], ["pdf"])
        self.assertEqual({a["kind"] for a in d_both["artifacts"]}, {"text", "pdf"})

        wc_partial = _make_stub(
            self._work,
            "wordcraft_partial",
            """
import sys
if sys.argv[1] == "text":
    print("텍스트만 성공")
else:
    sys.stderr.write("pdf fail")
    sys.exit(1)
""",
        )
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]):
            c_p, o_p = _run_cli(["extract", str(doc), "--mode", "both", "--json"], {"JOB_MANAGER_WORDCRAFT_CLI": str(wc_partial)})
        self.assertEqual(c_p, EXIT_OK)
        d_p = json.loads(o_p)
        self._track(d_p)
        self.assertEqual([a["kind"] for a in d_p["artifacts"]], ["text"])
        self.assertTrue(any("PDF 미생성" in w for w in d_p["warnings"]))

    def test_wordcraft_cli_failure_falls_back_to_soffice(self) -> None:
        doc = self._work / "fallback.doc"
        doc.write_bytes(b"OLE2")
        bad_wc = _make_stub(self._work, "wordcraft_bad", "import sys; sys.stderr.write('boom'); sys.exit(1)\n")
        good_so = _make_stub(
            self._work,
            "soffice_fb",
            """
import pathlib, sys
outdir = pathlib.Path(sys.argv[sys.argv.index("--outdir") + 1])
inp = pathlib.Path(sys.argv[-1])
(outdir / (inp.stem + ".pdf")).write_bytes(b"%PDF")
""",
        )
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]):
            code, out = _run_cli(
                ["extract", str(doc), "--mode", "auto", "--json"],
                {"JOB_MANAGER_WORDCRAFT_CLI": str(bad_wc), "JOB_MANAGER_SOFFICE": str(good_so)},
            )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["adapter"], "cli_legacy_doc:soffice")
        self.assertTrue(any("폴백" in w for w in data["warnings"]))

    def test_rhwp_python_optional_module_isolated_subprocess_and_partial_pdf(self) -> None:
        hwp = self._work / "sample.hwp"
        hwp.write_bytes(b"HWP5")
        mod_dir = self._work / "fake_site"
        mod_dir.mkdir()
        (mod_dir / "rhwp.py").write_text(
            """
from pathlib import Path
import os

class _Doc:
    def extract_text(self):
        return "파이썬 바인딩 HWP 본문"
    def export_pdf(self, out_path):
        if os.environ.get("FAKE_RHWP_FAIL_PDF") == "1":
            raise RuntimeError("pdf renderer unavailable")
        Path(out_path).write_bytes(b"%PDF-rhwp-py")

def parse(path):
    assert Path(path).is_file()
    return _Doc()
""",
            encoding="utf-8",
            newline="\n",
        )
        prev_pp = os.environ.get("PYTHONPATH", "")
        new_pp = str(mod_dir) + (os.pathsep + prev_pp if prev_pp else "")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=str(mod_dir / "rhwp.py")):
            code, out = _run_cli(
                ["extract", str(hwp), "--mode", "both", "--json"],
                {"PYTHONPATH": new_pp, "FAKE_RHWP_FAIL_PDF": "0"},
            )
            self.assertEqual(code, EXIT_OK)
            data = json.loads(out)
            self._track(data)
            self.assertEqual(data["adapter"], "cli_hwp:rhwp-python")
            self.assertEqual({a["kind"] for a in data["artifacts"]}, {"text", "pdf"})
            txt_art = [a["path"] for a in data["artifacts"] if a["kind"] == "text"][0]
            self.assertIn("파이썬 바인딩 HWP 본문", Path(txt_art).read_text(encoding="utf-8"))

            c_part, o_part = _run_cli(
                ["extract", str(hwp), "--mode", "both", "--json"],
                {"PYTHONPATH": new_pp, "FAKE_RHWP_FAIL_PDF": "1"},
            )
            self.assertEqual(c_part, EXIT_OK)
            d_part = json.loads(o_part)
            self._track(d_part)
            self.assertEqual([a["kind"] for a in d_part["artifacts"]], ["text"])
            self.assertTrue(any("PDF 미생성" in w for w in d_part["warnings"]))

            c_vis, o_vis = _run_cli(
                ["extract", str(hwp), "--mode", "visual", "--json"],
                {"PYTHONPATH": new_pp, "FAKE_RHWP_FAIL_PDF": "1"},
            )
            self.assertEqual(c_vis, EXIT_ERROR)
            self.assertIsNone(json.loads(o_vis)["out_dir"])

        # Child process ran with -B so fake_site must have zero __pycache__
        self.assertFalse((mod_dir / "__pycache__").exists())

    def test_rhwp_cli_pdf_failure_includes_native_skia_hint(self) -> None:
        from format_extractors.tool_locator import TOOL_SPECS
        self.assertIn("--features native-skia", str(TOOL_SPECS["rhwp"]["install_hint"]))

        hwp = self._work / "skia.hwp"
        hwp.write_bytes(b"HWP5")
        stub = _make_stub(
            self._work,
            "rhwp_noskia",
            "import sys; sys.stderr.write('export-pdf requires native-skia'); sys.exit(1)\n",
        )
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(["extract", str(hwp), "--mode", "visual", "--json"], {"JOB_MANAGER_RHWP": str(stub)})
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertIn("--features native-skia", data["summary"])

    def test_rhwp_python_ir_extracts_table_formula_furniture_and_warns_media(self) -> None:
        hwp = self._work / "form.hwp"
        hwp.write_bytes(b"HWP5")
        mod_dir = self._work / "fake_site_ir"
        mod_dir.mkdir()
        (mod_dir / "rhwp.py").write_text(
            """
import json
from pathlib import Path

class _Doc:
    def extract_text(self):
        return "표 바깥 문단만"
    def to_ir_json(self):
        return json.dumps({
            "body": [
                {"kind": "paragraph", "text": "표 바깥 문단"},
                {
                    "kind": "table",
                    "rows": 2,
                    "cols": 2,
                    "cells": [
                        {"row": 0, "col": 0, "blocks": [{"kind": "paragraph", "text": "평가 항목"}]},
                        {"row": 0, "col": 1, "blocks": [{"kind": "paragraph", "text": "점수"}]},
                        {"row": 1, "col": 0, "blocks": [{"kind": "paragraph", "text": "질문의 이해도"}]},
                        {"row": 1, "col": 1, "blocks": [{"kind": "paragraph", "text": "5점"}]},
                    ],
                },
                {"kind": "formula", "script": "y(t)", "text_alt": "y(t)"},
                {"kind": "picture", "image": {"uri": "bin://1"}},
            ],
            "furniture": {
                "page_headers": [],
                "page_footers": [],
                "footnotes": [{"kind": "paragraph", "text": "각주 설명"}],
                "endnotes": [],
            },
        }, ensure_ascii=False)
    def export_pdf(self, out_path):
        Path(out_path).write_bytes(b"%PDF-ir")

def parse(path):
    return _Doc()
""",
            encoding="utf-8",
            newline="\n",
        )
        prev_pp = os.environ.get("PYTHONPATH", "")
        new_pp = str(mod_dir) + (os.pathsep + prev_pp if prev_pp else "")
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=str(mod_dir / "rhwp.py")):
            code_a, out_a = _run_cli(["extract", str(hwp), "--mode", "auto", "--json"], {"PYTHONPATH": new_pp})
            code_b, out_b = _run_cli(["extract", str(hwp), "--mode", "both", "--json"], {"PYTHONPATH": new_pp})

        self.assertEqual((code_a, code_b), (EXIT_OK, EXIT_OK))
        da, db = json.loads(out_a), json.loads(out_b)
        self._track(da)
        self._track(db)
        text = Path(da["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("표 바깥 문단", text)
        self.assertIn("평가 항목 | 점수", text)
        self.assertIn("질문의 이해도 | 5점", text)
        self.assertIn("y(t)", text)
        self.assertIn("[각주]", text)
        self.assertIn("각주 설명", text)
        self.assertTrue(any("표 1건" in w for w in da["warnings"]))
        self.assertTrue(any("임베디드 이미지" in w and "1건" in w for w in da["warnings"]))
        # In --mode both with PDF generated, media warnings should not duplicate
        self.assertEqual({a["kind"] for a in db["artifacts"]}, {"text", "pdf"})
        self.assertFalse(any("표 1건" in w for w in db["warnings"]))
        self.assertFalse(any("임베디드 이미지" in w for w in db["warnings"]))

    def test_hwpx_nested_table_extracts_without_duplication(self) -> None:
        hwpx = self._work / "table.hwpx"
        xml = (
            '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" '
            'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph">'
            "<hp:p><hp:run><hp:t>머리 문단</hp:t></hp:run></hp:p>"
            "<hp:p><hp:run><hp:tbl><hp:tr>"
            "<hp:tc><hp:subList><hp:p><hp:run><hp:t>셀A</hp:t></hp:run></hp:p></hp:subList></hp:tc>"
            "<hp:tc><hp:subList><hp:p><hp:run><hp:t>셀B</hp:t></hp:run></hp:p></hp:subList></hp:tc>"
            "</hp:tr></hp:tbl></hp:run></hp:p>"
            "</hs:sec>"
        )
        with zipfile.ZipFile(hwpx, "w") as zf:
            zf.writestr("Contents/section0.xml", xml)
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(["extract", str(hwpx), "--mode", "auto", "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        text = Path(data["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("머리 문단", text)
        self.assertIn("셀A | 셀B", text)
        self.assertEqual(text.count("셀A"), 1)
        self.assertEqual(text.count("셀B"), 1)

    # --- Custom CLI Adapters (extractors.json) ---

    def _write_config(self, payload: object, name: str = "extractors.json") -> Path:
        cfg = self._work / name
        if isinstance(payload, str):
            cfg.write_text(payload, encoding="utf-8", newline="\n")
        else:
            cfg.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        return cfg

    def _write_py_script(self, name: str, body: str) -> Path:
        script = self._work / f"{name}.py"
        script.write_text(body, encoding="utf-8", newline="\n")
        return script

    def test_custom_01_missing_config_keeps_default_behavior_and_exposes_path(self) -> None:
        with mock.patch("extract_source.find_stale_temp_dirs", return_value=[]):
            code, out = _run_cli(["doctor", "--json"])
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertEqual(data["warnings"], [])
        self.assertEqual(len(data["tools"]), 7)
        self.assertEqual(data["custom_adapters"], [])
        self.assertEqual(data["custom_config"]["source"], "default")
        self.assertFalse(data["custom_config"]["exists"])
        self.assertTrue(data["custom_config"]["path"].endswith("extractors.json"))

    def test_custom_02_env_config_loads_and_doctor_json_reports_adapters(self) -> None:
        script = self._write_py_script("noop", "print('ok')\n")
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "my-rtf",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [str(script), "{input}"],
                        "stdout_to_text": True,
                    }
                ],
            }
        )
        with mock.patch("extract_source.find_stale_temp_dirs", return_value=[]):
            code, out = _run_cli(["doctor", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertEqual(data["warnings"], [])
        self.assertEqual(data["custom_config"]["source"], "env")
        self.assertTrue(data["custom_config"]["exists"])
        self.assertEqual(len(data["custom_adapters"]), 1)
        self.assertEqual(data["custom_adapters"][0]["name"], "custom:my-rtf")
        self.assertEqual(data["custom_adapters"][0]["source"], "custom")
        self.assertTrue(data["custom_adapters"][0]["available"])
        rtf_rows = [r for r in data["formats"] if r["ext"] == ".rtf"]
        self.assertEqual(len(rtf_rows), 1)
        self.assertEqual(rtf_rows[0]["strategy"], "custom:my-rtf")

    def test_custom_03_corrupt_json_and_bad_version_isolated_without_crash(self) -> None:
        bad_json = self._write_config("{broken json", "bad.json")
        bad_ver = self._write_config({"version": 99, "adapters": []}, "bad_ver.json")
        with mock.patch("extract_source.find_stale_temp_dirs", return_value=[]):
            c1, o1 = _run_cli(["doctor", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(bad_json)})
            c2, o2 = _run_cli(["doctor", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(bad_ver)})
        self.assertEqual((c1, c2), (EXIT_OK, EXIT_OK))
        d1, d2 = json.loads(o1), json.loads(o2)
        self.assertEqual(d1["custom_adapters"], [])
        self.assertTrue(any("파싱" in w or "extractors.json" in w for w in d1["warnings"]))
        self.assertEqual(d2["custom_adapters"], [])
        self.assertTrue(any("version" in w for w in d2["warnings"]))

    def test_custom_04_item_isolation_and_timeout_clamping(self) -> None:
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {"id": "no-cmd", "extensions": [".rtf"], "args": []},
                    {"id": "bad-ph", "extensions": [".rtf"], "command": sys.executable, "args": ["{unknown}"]},
                    {
                        "id": "bad-glob",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [],
                        "outputs": [{"kind": "text", "glob": "../leak.txt"}],
                    },
                    {
                        "id": "rel-cmd",
                        "extensions": [".rtf"],
                        "command": "./local_bin",
                        "args": [],
                    },
                    {
                        "id": "good-one",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [],
                        "timeout_seconds": 999,
                    },
                    {
                        "id": "good-one",
                        "extensions": [".odt"],
                        "command": sys.executable,
                        "args": [],
                    },
                    {
                        "id": "bad-hint",
                        "extensions": [".epub"],
                        "command": sys.executable,
                        "args": [],
                        "install_hint": 123,
                    },
                ],
            }
        )
        with mock.patch.dict(os.environ, {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)}, clear=False):
            res = load_user_config(es.REPO_ROOT)
        self.assertEqual([s.id for s in res.specs], ["good-one"])
        self.assertEqual(res.specs[0].timeout_seconds, 300)
        self.assertGreaterEqual(len(res.warnings), 7)

    def test_custom_05_prepend_first_priority_success(self) -> None:
        docx = self._work / "sample.docx"
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr("word/document.xml", "<w:document/>")
        script = self._write_py_script(
            "custom_docx",
            """
import pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
inp = pathlib.Path(sys.argv[2])
(out_dir / "content.txt").write_text("CUSTOM:" + inp.name, encoding="utf-8")
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "fast-docx",
                        "extensions": [".docx"],
                        "priority": "prepend",
                        "command": sys.executable,
                        "args": [str(script), "{out_dir}", "{input}"],
                    }
                ],
            }
        )
        code, out = _run_cli(["extract", str(docx), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["adapter"], "custom:fast-docx")
        text = Path(data["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertEqual(text, "CUSTOM:sample.docx")

    def test_custom_06_prepend_failure_deletes_temp_dir_and_falls_back_in_new_dir(self) -> None:
        docx = self._work / "fallback.docx"
        doc_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>내장 폴백 성공</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr("word/document.xml", doc_xml)
        record_file = self._work / "attempt1_dir.txt"
        script = self._write_py_script(
            "fail_and_leave_junk",
            f"""
import pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
(out_dir / "junk.txt").write_text("should be deleted", encoding="utf-8")
pathlib.Path({str(record_file)!r}).write_text(str(out_dir), encoding="utf-8")
sys.stderr.write("custom failed")
sys.exit(1)
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "bad-docx",
                        "extensions": [".docx"],
                        "priority": "prepend",
                        "command": sys.executable,
                        "args": [str(script), "{out_dir}"],
                    }
                ],
            }
        )
        code, out = _run_cli(["extract", str(docx), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        out2 = self._track(data)
        self.assertEqual(data["adapter"], "builtin_office")
        first_dir = Path(record_file.read_text(encoding="utf-8").strip())
        self.assertFalse(first_dir.exists())
        self.assertNotEqual(first_dir.resolve(), out2.resolve())
        self.assertFalse((out2 / "junk.txt").exists())

    def test_custom_07_append_fallback_after_builtin_failure(self) -> None:
        docx = self._work / "corrupt_for_append.docx"
        docx.write_bytes(b"not a zip")
        script = self._write_py_script(
            "append_docx",
            """
import pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
(out_dir / "recovered.txt").write_text("append recovered", encoding="utf-8")
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "rescue-docx",
                        "extensions": [".docx"],
                        "priority": "append",
                        "command": sys.executable,
                        "args": [str(script), "{out_dir}"],
                    }
                ],
            }
        )
        code, out = _run_cli(["extract", str(docx), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["adapter"], "custom:rescue-docx")
        self.assertTrue(any("폴백" in w for w in data["warnings"]))

    def test_custom_08_replace_shadowing_warning_and_uninstalled_exit_missing_tool(self) -> None:
        docx = self._work / "replaced.docx"
        docx.write_bytes(b"data")
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "other-prep",
                        "extensions": [".docx"],
                        "priority": "prepend",
                        "command": sys.executable,
                        "args": [],
                    },
                    {
                        "id": "missing-rep",
                        "extensions": [".docx"],
                        "priority": "replace",
                        "command": "definitely-not-installed-binary-xyz-999",
                        "args": ["{input}"],
                        "install_hint": "install custom tool",
                        "manual_alternative": "",
                    },
                ],
            }
        )
        code, out = _run_cli(["extract", str(docx), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_MISSING_TOOL)
        data = json.loads(out)
        self.assertEqual(data["status"], "missing_tool")
        self.assertEqual(data["missing_tools"], ["custom:missing-rep"])
        self.assertEqual(data["install_hints"], ["custom:missing-rep: install custom tool"])
        self.assertEqual(data["manual_alternatives"], [])
        self.assertTrue(any("replace" in w and "other-prep" in w for w in data["warnings"]))

    def test_custom_09_new_extension_inspect_and_extract_success(self) -> None:
        rtf = self._work / "note.rtf"
        rtf.write_text(r"{\rtf1 hello}", encoding="utf-8")
        script = self._write_py_script(
            "rtf_conv",
            """
import pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
stem = sys.argv[2]
(out_dir / f"{stem}.txt").write_text("RTF parsed", encoding="utf-8")
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "rtf-tool",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [str(script), "{out_dir}", "{stem}"],
                    }
                ],
            }
        )
        c_ins, o_ins = _run_cli(["inspect", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(c_ins, EXIT_OK)
        ins_data = json.loads(o_ins)
        self.assertTrue(ins_data["supported"])
        self.assertTrue(ins_data["available"])
        self.assertEqual(ins_data["input_path"], str(rtf))
        self.assertEqual(ins_data["adapter"], "custom:rtf-tool")

        c_txt, o_txt = _run_cli(["inspect", str(rtf)], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(c_txt, EXIT_OK)
        self.assertIn(str(rtf), o_txt)

        c_ext, o_ext = _run_cli(["extract", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(c_ext, EXIT_OK)
        ext_data = json.loads(o_ext)
        self._track(ext_data)
        self.assertEqual(ext_data["adapter"], "custom:rtf-tool")
        self.assertIn("RTF parsed", Path(ext_data["artifacts"][0]["path"]).read_text(encoding="utf-8"))

    def test_custom_10_stdout_to_text_streams_and_deletes_whitespace_only(self) -> None:
        rtf = self._work / "stream.rtf"
        rtf.write_text("body", encoding="utf-8")
        ok_script = self._write_py_script("stdout_ok", "print('스트리밍 본문 완료')\n")
        ws_script = self._write_py_script("stdout_ws", "print('   \\n\\t  ')\n")
        cfg_ok = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "s-ok",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [str(ok_script)],
                        "stdout_to_text": True,
                    }
                ],
            },
            "ok.json",
        )
        cfg_ws = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "s-ws",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [str(ws_script)],
                        "stdout_to_text": True,
                    }
                ],
            },
            "ws.json",
        )
        c1, o1 = _run_cli(["extract", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg_ok)})
        self.assertEqual(c1, EXIT_OK)
        d1 = json.loads(o1)
        self._track(d1)
        self.assertEqual(d1["artifacts"][0]["kind"], "text")
        self.assertIn("스트리밍 본문 완료", Path(d1["artifacts"][0]["path"]).read_text(encoding="utf-8"))

        c2, o2 = _run_cli(["extract", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg_ws)})
        self.assertEqual(c2, EXIT_ERROR)
        d2 = json.loads(o2)
        self.assertIsNone(d2["out_dir"])
        self.assertIn("유효한 산출물", d2["summary"])

    def test_custom_11_stdout_to_text_overflow_fail_closed_without_fallback(self) -> None:
        docx = self._work / "big_stdout.docx"
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>ok</w:t></w:r></w:p></w:body></w:document>',
            )
        spam_script = self._write_py_script(
            "spam_stdout",
            "import sys\nsys.stdout.buffer.write(b'A' * 200000)\nsys.stdout.buffer.flush()\n",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "spam",
                        "extensions": [".docx"],
                        "priority": "prepend",
                        "command": sys.executable,
                        "args": [str(spam_script)],
                        "stdout_to_text": True,
                    }
                ],
            }
        )
        with mock.patch("format_extractors.custom_cli.MAX_EXTRACT_BYTES", 1024):
            code, out = _run_cli(["extract", str(docx), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertEqual(data["adapter"], "custom:spam")
        self.assertIn("보안 경계 위반", data["summary"])

    def test_custom_12_explicit_outputs_glob_auto_map_and_marker_restore(self) -> None:
        rtf = self._work / "multi.rtf"
        rtf.write_text("x", encoding="utf-8")
        script = self._write_py_script(
            "make_files",
            """
import pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
(out_dir / ".job-manager-temp").unlink(missing_ok=True)
(out_dir / "sub").mkdir(exist_ok=True)
(out_dir / "sub" / "a.custom").write_text("glob match", encoding="utf-8")
(out_dir / "ignored.bin").write_bytes(b"123")
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "glob-tool",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [str(script), "{out_dir}"],
                        "outputs": [{"kind": "text", "glob": "**/*.custom"}],
                    }
                ],
            }
        )
        code, out = _run_cli(["extract", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        od = self._track(data)
        self.assertTrue((od / contracts.TEMP_MARKER).is_file())
        self.assertEqual(len(data["artifacts"]), 1)
        self.assertTrue(data["artifacts"][0]["path"].endswith("a.custom"))

    def test_custom_13_zero_artifacts_returns_error_and_cleans_temp(self) -> None:
        rtf = self._work / "empty_out.rtf"
        rtf.write_text("x", encoding="utf-8")
        script = self._write_py_script("no_output", "pass\n")
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "empty-tool",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [str(script)],
                    }
                ],
            }
        )
        code, out = _run_cli(["extract", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertIn("유효한 산출물", data["summary"])

    def test_custom_14_symlink_escape_blocked_fail_closed_no_fallback(self) -> None:
        docx = self._work / "sym.docx"
        with zipfile.ZipFile(docx, "w") as zf:
            zf.writestr(
                "word/document.xml",
                '<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>ok</w:t></w:r></w:p></w:body></w:document>',
            )
        script = self._write_py_script(
            "emit_file",
            """
import pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
(out_dir / "leak.txt").write_text("secret", encoding="utf-8")
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "sym-tool",
                        "extensions": [".docx"],
                        "priority": "prepend",
                        "command": sys.executable,
                        "args": [str(script), "{out_dir}"],
                    }
                ],
            }
        )
        orig_is_symlink = Path.is_symlink

        def _fake_symlink(self_path: Path) -> bool:
            if self_path.name == "leak.txt":
                return True
            return orig_is_symlink(self_path)

        with mock.patch.object(Path, "is_symlink", _fake_symlink):
            code, out = _run_cli(["extract", str(docx), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertEqual(data["adapter"], "custom:sym-tool")
        self.assertIn("심볼릭 링크", data["summary"])

    def test_custom_15_output_budget_file_count_and_bytes_blocked(self) -> None:
        out_dir = self._work / "budget_out"
        out_dir.mkdir()
        (out_dir / contracts.TEMP_MARKER).write_text("m\n", encoding="utf-8")
        for idx in range(5):
            (out_dir / f"f{idx}.txt").write_bytes(b"12345")
        with mock.patch.object(contracts, "MAX_EXTRACT_FILES", 3):
            with self.assertRaises(contracts.ExtractSecurityError):
                contracts.collect_safe_artifacts(out_dir)
        with mock.patch.object(contracts, "MAX_EXTRACT_BYTES", 10):
            with self.assertRaises(contracts.ExtractSecurityError):
                contracts.collect_safe_artifacts(out_dir)

    def test_custom_16_timeout_kills_process_and_cleans_temp(self) -> None:
        rtf = self._work / "slow.rtf"
        rtf.write_text("x", encoding="utf-8")
        script = self._write_py_script("hang_tool", "import time\ntime.sleep(10)\n")
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "hang",
                        "extensions": [".rtf"],
                        "command": sys.executable,
                        "args": [str(script)],
                        "timeout_seconds": 1,
                    }
                ],
            }
        )
        code, out = _run_cli(["extract", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(code, EXIT_ERROR)
        data = json.loads(out)
        self.assertIsNone(data["out_dir"])
        self.assertIn("타임아웃", data["summary"])

    def test_custom_17_config_inside_repo_refused_without_reading(self) -> None:
        inside_cfg = es.REPO_ROOT / "README.md"
        with mock.patch.dict(os.environ, {"JOB_MANAGER_EXTRACTORS_CONFIG": str(inside_cfg)}, clear=False):
            res = load_user_config(es.REPO_ROOT)
        self.assertEqual(res.specs, [])
        self.assertTrue(any("저장소 내부" in w for w in res.warnings))

    def test_custom_18_modes_text_only_auto_fallback_and_single_pass_substitution(self) -> None:
        # Filename contains literal {out_dir} token to verify single-pass regex substitution
        rtf = self._work / "report_{out_dir}.rtf"
        rtf.write_text("x", encoding="utf-8")
        script = self._write_py_script(
            "mode_echo",
            """
import pathlib, sys
out_dir = pathlib.Path(sys.argv[1])
inp_str = sys.argv[2]
mode_str = sys.argv[3]
(out_dir / "content.txt").write_text(f"INP={inp_str}|MODE={mode_str}", encoding="utf-8")
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "rtf-text-only",
                        "extensions": [".rtf"],
                        "modes": ["text"],
                        "command": sys.executable,
                        "args": [str(script), "{out_dir}", "{input}", "{mode}"],
                    }
                ],
            }
        )
        c_doc, o_doc = _run_cli(["doctor", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(c_doc, EXIT_OK)
        rtf_fmt = [r for r in json.loads(o_doc)["formats"] if r["ext"] == ".rtf"][0]
        self.assertEqual(rtf_fmt["strategy"], "custom:rtf-text-only")
        self.assertTrue(rtf_fmt["available"])

        c_ins, o_ins = _run_cli(["inspect", str(rtf), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(c_ins, EXIT_OK)
        self.assertTrue(json.loads(o_ins)["available"])

        c_ext, o_ext = _run_cli(["extract", str(rtf), "--mode", "auto", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)})
        self.assertEqual(c_ext, EXIT_OK)
        ext_data = json.loads(o_ext)
        self._track(ext_data)
        txt = Path(ext_data["artifacts"][0]["path"]).read_text(encoding="utf-8")
        self.assertIn("report_{out_dir}.rtf", txt)
        self.assertIn("|MODE=auto", txt)

    def test_custom_19_zip_entry_filter_replace_prepend_and_inspect_fallback(self) -> None:
        zpath = self._work / "bundle.zip"
        with zipfile.ZipFile(zpath, "w") as zf:
            zf.writestr("keep.txt", "kept content")
            zf.writestr("skip.md", "skipped")
        ok_script = self._write_py_script("zip_noop", "import pathlib, sys; (pathlib.Path(sys.argv[1]) / 'a.txt').write_text('custom', encoding='utf-8')\n")

        # 1) replace (built-in zip absent) -> EXIT_USAGE (2)
        cfg_rep = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {"id": "z-rep", "extensions": [".zip"], "priority": "replace", "command": sys.executable, "args": [str(ok_script), "{out_dir}"]}
                ],
            },
            "z_rep.json",
        )
        c_rep, _ = _run_cli(["extract", str(zpath), "--entry", "keep.txt", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg_rep)})
        self.assertEqual(c_rep, EXIT_USAGE)

        # 2) uninstalled replace -> EXIT_MISSING_TOOL (3)
        cfg_rep_miss = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {"id": "z-rep-miss", "extensions": [".zip"], "priority": "replace", "command": "no-such-zip-tool-999", "args": []}
                ],
            },
            "z_rep_miss.json",
        )
        c_miss, _ = _run_cli(["extract", str(zpath), "--entry", "keep.txt", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg_rep_miss)})
        self.assertEqual(c_miss, EXIT_MISSING_TOOL)

        # 3) available prepend -> warning + built-in zip executes
        cfg_prep = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {"id": "z-prep", "extensions": [".zip"], "priority": "prepend", "command": sys.executable, "args": [str(ok_script), "{out_dir}"]}
                ],
            },
            "z_prep.json",
        )
        c_prep, o_prep = _run_cli(["extract", str(zpath), "--entry", "keep.txt", "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg_prep)})
        self.assertEqual(c_prep, EXIT_OK)
        d_prep = json.loads(o_prep)
        self._track(d_prep)
        self.assertEqual(d_prep["adapter"], "builtin_archive")
        self.assertTrue(any("내장 zip" in w for w in d_prep["warnings"]))

        # 4) uninstalled prepend -> inspect falls back to ZipExtractor.inspect() and returns entries
        cfg_prep_miss = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {"id": "z-prep-miss", "extensions": [".zip"], "priority": "prepend", "command": "no-such-zip-tool-999", "args": []}
                ],
            },
            "z_prep_miss.json",
        )
        c_ins, o_ins = _run_cli(["inspect", str(zpath), "--json"], {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg_prep_miss)})
        self.assertEqual(c_ins, EXIT_OK)
        d_ins = json.loads(o_ins)
        self.assertEqual(d_ins["adapter"], "builtin_archive")
        self.assertTrue(d_ins["available"])
        self.assertEqual(len(d_ins["entries"]), 2)

    def test_custom_20_hwpx_both_three_tier_no_false_warning_and_stderr_drain(self) -> None:
        hwpx = self._work / "doc.hwpx"
        with zipfile.ZipFile(hwpx, "w") as zf:
            zf.writestr(
                "Contents/section0.xml",
                '<hs:sec xmlns:hs="http://www.hancom.co.kr/hwpml/2011/section" xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"><hp:p><hp:run><hp:t>본문</hp:t></hp:run></hp:p></hs:sec>',
            )
        noisy_fail = self._write_py_script(
            "noisy_fail",
            "import sys\nsys.stderr.buffer.write(b'E' * 200000)\nsys.stderr.buffer.flush()\nsys.exit(1)\n",
        )
        hwp_ok = _make_stub(
            self._work,
            "rhwp_tier2",
            """
import json, pathlib, sys
if sys.argv[1] == "export-text":
    print(json.dumps({"text": "HWP 2단 본문"}, ensure_ascii=False))
elif sys.argv[1] == "export-pdf":
    out_pdf = pathlib.Path(sys.argv[sys.argv.index("-o") + 1])
    out_pdf.write_bytes(b"%PDF-1.4")
""",
        )
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {
                        "id": "noisy-hwp",
                        "extensions": [".hwpx"],
                        "modes": ["both"],
                        "priority": "prepend",
                        "command": sys.executable,
                        "args": [str(noisy_fail)],
                    }
                ],
            }
        )
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]), \
             mock.patch("format_extractors.tool_locator._find_python_module", return_value=None):
            code, out = _run_cli(
                ["extract", str(hwpx), "--mode", "both", "--json"],
                {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg), "JOB_MANAGER_RHWP": str(hwp_ok)},
            )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self._track(data)
        self.assertEqual(data["adapter"], "cli_hwp:rhwp")
        self.assertFalse(any("PDF 없이 내장 XML" in w for w in data["warnings"]))

    def test_custom_21_windows_batch_blocked_and_cache_namespace_isolated(self) -> None:
        bat = self._work / "evil.bat"
        bat.write_text("@echo off\r\necho hi\r\n", encoding="utf-8")
        spec = CustomAdapterSpec(
            id="rhwp",
            extensions=(".hwp",),
            modes=("auto",),
            priority="prepend",
            command=str(bat),
            env="",
            args=("{input}",),
            stdout_to_text=False,
            timeout_seconds=10,
            outputs=(),
            install_hint="",
            manual_alternative="",
        )
        loc = ToolLocator()
        with mock.patch("format_extractors.tool_locator.os.name", "nt"):
            st_custom = loc.find_custom(spec)
        self.assertFalse(st_custom.available)
        self.assertEqual(st_custom.name, "custom:rhwp")
        self.assertTrue(any(".bat/.cmd" in w for w in loc.warnings))

        # Built-in "rhwp" cache key must remain completely separate from "custom:rhwp"
        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]):
            st_builtin = loc.find("rhwp")
        self.assertEqual(st_builtin.name, "rhwp")
        self.assertIn("custom:rhwp", loc._cache)
        self.assertIn("rhwp", loc._cache)

    def test_custom_22_fast_exit_stdout_overflow_drive_rel_cmd_and_lexical_repo_check(self) -> None:
        # 1) Fast-exit process writing slightly over max_stdout_bytes into OS pipe buffer must still fail-closed
        fast_script = self._write_py_script(
            "fast_overflow",
            "import sys\nsys.stdout.buffer.write(b'X' * 1025)\nsys.stdout.buffer.flush()\n",
        )
        out_file = self._work / "fast_out.txt"
        with self.assertRaises(contracts.ExtractSecurityError):
            contracts.run_cli_subprocess(
                [sys.executable, str(fast_script)],
                timeout=10,
                cwd=self._work,
                stdout_to_file=out_file,
                max_stdout_bytes=1024,
                max_stderr_bytes=contracts.STREAM_CHUNK_BYTES,
            )

        # 2) Drive-relative command ("C:tool.exe") rejected in schema validation
        cfg = self._write_config(
            {
                "version": 1,
                "adapters": [
                    {"id": "drv-rel", "extensions": [".rtf"], "command": "C:tool.exe", "args": []}
                ],
            },
            "drv_rel.json",
        )
        with mock.patch.dict(os.environ, {"JOB_MANAGER_EXTRACTORS_CONFIG": str(cfg)}, clear=False):
            res = load_user_config(es.REPO_ROOT)
        self.assertEqual(res.specs, [])
        self.assertTrue(any("절대 경로" in w for w in res.warnings))

        # 3) Lexical repo-interior path caught even if resolve() points outside repo
        lexical_inside = es.REPO_ROOT / "symlink_to_outside.json"
        with mock.patch.object(Path, "resolve", return_value=self._work / "outside.json"):
            self.assertTrue(contracts.is_inside_repo(lexical_inside, es.REPO_ROOT))

    # --- pdfcraft-cli & Windows sandbox temp fallback ---

    def test_pdfcraft_cli_missing_and_stub_text_visual_both(self) -> None:
        pdf = self._work / "resume.pdf"
        pdf.write_bytes(b"%PDF-1.4\n")

        with mock.patch("shutil.which", return_value=None), \
             mock.patch("format_extractors.tool_locator._standard_candidates", return_value=[]):
            code_miss, out_miss = _run_cli(["extract", str(pdf), "--json"])
        self.assertEqual(code_miss, EXIT_MISSING_TOOL)
        miss_data = json.loads(out_miss)
        self.assertEqual(miss_data["status"], "missing_tool")
        self.assertEqual(miss_data["missing_tools"], ["pdfcraft-cli"])

        stub = _make_stub(
            self._work,
            "pdfcraft_ok",
            """
import json, pathlib, sys
cmd = sys.argv[1]
if cmd == "info":
    print(json.dumps({"page_count": 2, "title": "이력서"}))
elif cmd == "text":
    print("홍길동 백엔드 엔지니어\\f프로젝트 요약")
elif cmd == "render":
    out_idx = sys.argv.index("--out") + 1
    pathlib.Path(sys.argv[out_idx]).write_bytes(b"\\x89PNG\\r\\n\\x1a\\n")
else:
    sys.exit(2)
""",
        )
        c_txt, o_txt = _run_cli(["extract", str(pdf), "--mode", "text", "--json"], {"JOB_MANAGER_PDFCRAFT_CLI": str(stub)})
        self.assertEqual(c_txt, EXIT_OK)
        d_txt = json.loads(o_txt)
        self._track(d_txt)
        self.assertTrue(any(a["kind"] == "text" for a in d_txt["artifacts"]))
        txt_path = next(Path(a["path"]) for a in d_txt["artifacts"] if a["kind"] == "text")
        self.assertIn("홍길동", txt_path.read_text(encoding="utf-8"))

        c_both, o_both = _run_cli(["extract", str(pdf), "--mode", "both", "--json"], {"JOB_MANAGER_PDFCRAFT_CLI": str(stub)})
        self.assertEqual(c_both, EXIT_OK)
        d_both = json.loads(o_both)
        self._track(d_both)
        imgs = [a for a in d_both["artifacts"] if a["kind"] == "image"]
        self.assertEqual(len(imgs), 2)

    def test_standard_candidates_detect_pdfcraft_in_artcraft_dir(self) -> None:
        fake_local = self._work / "LocalAppData"
        pdf_dir = fake_local / "Programs" / "ArtCraft" / "PdfCraft"
        pdf_dir.mkdir(parents=True)
        suffix = ".exe" if os.name == "nt" else ""
        pdf_bin = pdf_dir / f"pdfcraft-cli{suffix}"
        pdf_bin.write_text("stub", encoding="utf-8")

        if os.name == "nt":
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(fake_local), "JOB_MANAGER_PDFCRAFT_CLI": ""}, clear=False), \
                 mock.patch("shutil.which", return_value=None):
                st = ToolLocator().find("pdfcraft-cli")
            self.assertTrue(st.available)
            self.assertEqual(st.source, "standard")
            self.assertEqual(Path(st.path or "").resolve(), pdf_bin.resolve())

    def test_create_extract_temp_dir_windows_permission_error_fallback(self) -> None:
        real_write_text = Path.write_text
        calls = {"n": 0}

        def flaky_write_text(path_obj: Path, data: str, *args: object, **kwargs: object) -> int:
            if path_obj.name == contracts.TEMP_MARKER and calls["n"] == 0:
                calls["n"] += 1
                raise PermissionError(13, "Permission denied", str(path_obj))
            return real_write_text(path_obj, data, *args, **kwargs)

        with mock.patch("format_extractors.contracts.os.name", "nt"), \
             mock.patch.object(Path, "write_text", flaky_write_text):
            td = contracts.create_extract_temp_dir(es.REPO_ROOT)
        self._created_temps.append(td)
        self.assertTrue((td / contracts.TEMP_MARKER).is_file())
        self.assertTrue(td.name.startswith(contracts.TEMP_PREFIX))


if __name__ == "__main__":
    unittest.main()
