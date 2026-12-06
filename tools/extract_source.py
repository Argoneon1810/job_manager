"""job_manager 공용 로컬 특수 포맷 진단·추출·정리 CLI.

사용:
  python -X utf8 tools/extract_source.py doctor [--json]
  python -X utf8 tools/extract_source.py inspect <input_file> [--mode auto|text|visual|both] [--json]
  python -X utf8 tools/extract_source.py extract <input_file> [--mode auto|text|visual|both] [--entry vpath]... [--ext exts] [--json]
  python -X utf8 tools/extract_source.py cleanup <temp_dir> [--json]

종료 코드: 0 정상, 1 실행·파싱·보안 한도 실패, 2 인자·경로·격리 경계 위반, 3 선택 외부 CLI 미설치(우아한 강등)
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
import shutil
import zipfile
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from format_extractors import (  # noqa: E402
    EXIT_ERROR,
    EXIT_MISSING_TOOL,
    EXIT_OK,
    EXIT_USAGE,
    BoundaryError,
    ExtractResult,
    ExtractorRegistry,
    ExtractSecurityError,
    ToolLocator,
    UserConfigResult,
    load_user_config,
)
from format_extractors.builtin_archive import ZipExtractor  # noqa: E402
from format_extractors.contracts import (  # noqa: E402
    create_extract_temp_dir,
    find_stale_temp_dirs,
    safe_cleanup_dir,
    validated_temp_root,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _normalize_exts(raw: str | None) -> set[str] | None:
    if not raw:
        return None
    exts: set[str] = set()
    for part in raw.split(","):
        item = part.strip().lower()
        if not item:
            continue
        exts.add(item if item.startswith(".") else f".{item}")
    return exts or None


def _emit(payload: dict[str, Any], as_json: bool, text_lines: list[str]) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for line in text_lines:
            print(line)


def _bootstrap() -> tuple[UserConfigResult, ExtractorRegistry]:
    """1단계 기동 조립: 로컬 사용자 설정을 로드하고 레지스트리를 구성한다."""
    config = load_user_config(REPO_ROOT)
    registry = ExtractorRegistry(config.specs)
    return config, registry


def _dedupe_preserve(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _collect_missing_guidance(statuses: list[Any]) -> tuple[list[str], list[str], list[str]]:
    missing_tools = _dedupe_preserve([s.name for s in statuses])
    install_hints = _dedupe_preserve(
        [f"{s.name}: {s.install_hint}" for s in statuses if getattr(s, "install_hint", "")]
    )
    manual_alts = _dedupe_preserve(
        [s.manual_alternative for s in statuses if getattr(s, "manual_alternative", "")]
    )
    return missing_tools, install_hints, manual_alts


def _cmd_doctor(args: argparse.Namespace) -> int:
    config, registry = _bootstrap()
    locator = ToolLocator()
    tools = locator.all_statuses()
    custom_adapters = [locator.find_custom(spec) for spec in config.specs]
    formats = registry.format_statuses(locator)
    stale = find_stale_temp_dirs(REPO_ROOT)
    warnings = list(config.warnings) + list(registry.registry_warnings) + list(locator.warnings)
    if stale:
        warnings.append(
            f"잔존 임시 추출 폴더 {len(stale)}건 감지 — 확인 후 tools/extract_source.py cleanup <temp_dir> 로 삭제하세요."
        )
    custom_config_info = {
        "path": str(config.config_path),
        "source": config.source,
        "exists": config.exists,
    }
    payload = {
        "tools": [t.to_dict() for t in tools],
        "formats": formats,
        "stale_temp_dirs": stale,
        "warnings": warnings,
        "custom_config": custom_config_info,
        "custom_adapters": [t.to_dict() for t in custom_adapters],
    }
    lines = ["[외부 선택 CLI 탐지]"]
    for t in tools:
        if t.available:
            state = f"설치됨 ({t.source}: {t.path})"
        elif t.install_hint:
            state = f"미설치 — 설치: {t.install_hint}"
        else:
            state = "미설치"
        lines.append(f"- {t.name} ({', '.join(t.formats)}): {state}")
    lines.append("[사용자 정의 어댑터 설정]")
    lines.append(
        f"- 경로: {custom_config_info['path']} (출처: {custom_config_info['source']}, 존재: {'예' if custom_config_info['exists'] else '아니오'})"
    )
    for t in custom_adapters:
        if t.available:
            state = f"설치됨 ({t.source}: {t.path})"
        elif t.install_hint:
            state = f"미설치 — 설치: {t.install_hint}"
        else:
            state = "미설치"
        lines.append(f"- {t.name} ({', '.join(t.formats)}): {state}")
    lines.append("[지원 포맷 가용성]")
    for f in formats:
        lines.append(f"- {f['ext']}: {f['strategy']} -> {'사용 가능' if f['available'] else '외부 CLI 필요'}")
    if stale:
        lines.append(f"[잔존 임시 폴더 ({len(stale)}건)]")
        for s in stale:
            lines.append(f"- {s}")
    for w in warnings:
        lines.append(f"[경고] {w}")
    _emit(payload, args.json, lines)
    return EXIT_OK


def _cmd_inspect(args: argparse.Namespace) -> int:
    config, registry = _bootstrap()
    boot_warnings = list(config.warnings) + list(registry.registry_warnings)
    input_path = Path(args.input_file)
    if not input_path.is_file():
        payload = {
            "status": "error",
            "input_path": str(input_path),
            "summary": f"입력 파일이 없습니다: {input_path}",
            "warnings": boot_warnings,
        }
        lines = [f"[오류] 입력 파일이 없습니다: {input_path}", *[f"[경고] {w}" for w in boot_warnings]]
        _emit(payload, args.json, lines)
        return EXIT_USAGE

    ext = input_path.suffix.lower()
    mode = getattr(args, "mode", "auto")
    locator = ToolLocator()
    chain = registry.resolve_chain(ext, mode)
    if not chain:
        warnings = boot_warnings + list(locator.warnings)
        payload = {
            "input_path": str(input_path),
            "format": ext,
            "supported": False,
            "adapter": None,
            "available": False,
            "missing_tools": [],
            "entries": [],
            "total_size": 0,
            "ext_summary": {},
            "warnings": warnings,
        }
        lines = [f"포맷: {ext or '(없음)'} / 미지원 확장자", *[f"[경고] {w}" for w in warnings]]
        _emit(payload, args.json, lines)
        return EXIT_OK

    active_adapter = None
    missing_statuses: list[Any] = []
    for extractor in chain:
        avail, statuses = extractor.check_available(mode, locator)
        if avail:
            active_adapter = extractor
            break
        missing_statuses.extend(statuses)

    target_adapter = active_adapter if active_adapter is not None else chain[0]
    try:
        info = target_adapter.inspect(input_path, locator, repo_root=REPO_ROOT)
    except BoundaryError as exc:
        err_warnings = boot_warnings + list(locator.warnings)
        _emit(
            {"status": "error", "summary": str(exc), "warnings": err_warnings},
            args.json,
            [f"[오류] {exc}", *[f"[경고] {w}" for w in err_warnings]],
        )
        return EXIT_USAGE
    except (ExtractSecurityError, zipfile.BadZipFile, OSError, ValueError) as exc:
        err_warnings = boot_warnings + list(locator.warnings)
        _emit(
            {"status": "error", "summary": str(exc), "warnings": err_warnings},
            args.json,
            [f"[오류] {exc}", *[f"[경고] {w}" for w in err_warnings]],
        )
        return EXIT_ERROR

    if active_adapter is not None:
        info["available"] = True
        info["adapter"] = active_adapter.name
        info["missing_tools"] = []
        if "install_hints" in info:
            info["install_hints"] = []
        if "manual_alternatives" in info:
            info["manual_alternatives"] = []
    else:
        m_tools, m_hints, m_alts = _collect_missing_guidance(missing_statuses)
        info["available"] = False
        info["missing_tools"] = m_tools
        info["install_hints"] = m_hints
        info["manual_alternatives"] = m_alts

    info["warnings"] = boot_warnings + list(locator.warnings) + list(info.get("warnings", []))
    lines = [
        f"파일: {info['input_path']}",
        f"포맷: {info['format']} / 어댑터: {info['adapter']} / 가용: {'예' if info['available'] else '아니오'}",
    ]
    if info.get("missing_tools"):
        lines.append(f"미설치 도구: {', '.join(info['missing_tools'])}")
    if info.get("entries"):
        lines.append(f"엔트리: {len(info['entries'])}건 / 총 크기: {info.get('total_size', 0)} bytes")
        if info.get("ext_summary"):
            ext_str = ", ".join(f"{k}:{v}" for k, v in sorted(info["ext_summary"].items()))
            lines.append(f"확장자 요약: {ext_str}")
        for item in info["entries"][:30]:
            lines.append(f"- {item['vpath']} ({item['size']} bytes, depth={item['depth']})")
        if len(info["entries"]) > 30:
            lines.append(f"... 외 {len(info['entries']) - 30}건")
    for w in info["warnings"]:
        lines.append(f"[경고] {w}")
    _emit(info, args.json, lines)
    return EXIT_OK


def _render_extract_text(res: ExtractResult) -> list[str]:
    lines = [
        f"상태: {res.status} / 포맷: {res.format} / 어댑터: {res.adapter}",
        f"요약: {res.summary}",
    ]
    if res.out_dir:
        lines.append(f"임시 폴더: {res.out_dir}")
    for art in res.artifacts:
        lines.append(f"- [{art['kind']}] {art['path']}")
    for w in res.warnings:
        lines.append(f"[경고] {w}")
    if res.missing_tools:
        lines.append(f"미설치 도구: {', '.join(res.missing_tools)}")
    for hint in res.install_hints:
        lines.append(f"설치 안내: {hint}")
    for alt in res.manual_alternatives:
        lines.append(f"수동 대안: {alt}")
    return lines


def _cmd_extract(args: argparse.Namespace) -> int:
    config, registry = _bootstrap()
    boot_warnings = list(config.warnings) + list(registry.registry_warnings)
    input_path = Path(args.input_file)
    if not input_path.is_file():
        res = ExtractResult(
            status="unsupported",
            input_path=str(input_path),
            format=input_path.suffix.lower(),
            adapter="none",
            summary=f"입력 파일이 없습니다: {input_path}",
            warnings=boot_warnings,
        )
        _emit(res.to_dict(), args.json, _render_extract_text(res))
        return EXIT_USAGE

    ext = input_path.suffix.lower()
    chain = registry.resolve_chain(ext, args.mode)
    if not chain:
        res = ExtractResult(
            status="unsupported",
            input_path=str(input_path),
            format=ext,
            adapter="none",
            summary=f"지원하지 않는 확장자입니다: {ext or '(없음)'}",
            warnings=boot_warnings,
        )
        _emit(res.to_dict(), args.json, _render_extract_text(res))
        return EXIT_USAGE

    entries_filter = list(args.entry) if args.entry else None
    exts_filter = _normalize_exts(args.ext)
    if (entries_filter or exts_filter) and ext != ".zip":
        res = ExtractResult(
            status="unsupported",
            input_path=str(input_path),
            format=ext,
            adapter="none",
            summary="--entry/--ext 옵션은 .zip 포맷에서만 사용할 수 있습니다.",
            warnings=boot_warnings,
        )
        _emit(res.to_dict(), args.json, _render_extract_text(res))
        return EXIT_USAGE

    try:
        validated_temp_root(REPO_ROOT)
    except BoundaryError as exc:
        res = ExtractResult(
            status="unsupported",
            input_path=str(input_path),
            format=ext,
            adapter="none",
            summary=str(exc),
            warnings=boot_warnings,
        )
        _emit(res.to_dict(), args.json, _render_extract_text(res))
        return EXIT_USAGE

    locator = ToolLocator()
    available_extractors = []
    missing_statuses = []
    for extractor in chain:
        avail, statuses = extractor.check_available(args.mode, locator)
        if avail:
            available_extractors.append(extractor)
        else:
            missing_statuses.extend(statuses)

    if not available_extractors:
        m_tools, m_hints, m_alts = _collect_missing_guidance(missing_statuses)
        res = ExtractResult(
            status="missing_tool",
            input_path=str(input_path),
            format=ext,
            adapter=chain[0].name,
            summary=f"{ext} 처리에 필요한 외부 선택 CLI가 설치되어 있지 않습니다.",
            warnings=boot_warnings + list(locator.warnings),
            missing_tools=m_tools,
            install_hints=m_hints,
            manual_alternatives=m_alts,
        )
        _emit(res.to_dict(), args.json, _render_extract_text(res))
        return EXIT_MISSING_TOOL

    accumulated_warnings = boot_warnings + list(locator.warnings)
    if (entries_filter or exts_filter) and ext == ".zip":
        zip_extractor = next((e for e in available_extractors if isinstance(e, ZipExtractor)), None)
        if zip_extractor is None:
            res = ExtractResult(
                status="unsupported",
                input_path=str(input_path),
                format=ext,
                adapter=available_extractors[0].name,
                summary="사용자 정의 .zip 어댑터는 --entry/--ext 필터를 지원하지 않으며 가용한 내장 zip 어댑터가 없습니다.",
                warnings=accumulated_warnings,
            )
            _emit(res.to_dict(), args.json, _render_extract_text(res))
            return EXIT_USAGE
        if not isinstance(available_extractors[0], ZipExtractor):
            accumulated_warnings.append(
                "--entry/--ext 필터 요청으로 사용자 정의 .zip 어댑터를 건너뛰고 내장 zip 어댑터를 사용했습니다."
            )
        available_extractors = [zip_extractor]

    if ext == ".hwpx" and args.mode == "both" and available_extractors[0].name == "builtin_office":
        accumulated_warnings.append("외부 HWP CLI 미설치로 PDF 없이 내장 XML 텍스트만 추출했습니다.")

    final_res: ExtractResult | None = None
    active_out_dir: Path | None = None
    current_adapter_name = available_extractors[0].name
    try:
        for idx, extractor in enumerate(available_extractors):
            current_adapter_name = extractor.name
            attempt_dir = create_extract_temp_dir(REPO_ROOT)
            active_out_dir = attempt_dir
            res = extractor.extract(
                input_path,
                attempt_dir,
                args.mode,
                locator,
                entries=entries_filter,
                exts=exts_filter,
                repo_root=REPO_ROOT,
            )
            if res.status == "ok":
                res.warnings = accumulated_warnings + res.warnings
                final_res = res
                break
            shutil.rmtree(attempt_dir, ignore_errors=True)
            active_out_dir = None
            res.out_dir = None
            if idx + 1 < len(available_extractors):
                next_extractor = available_extractors[idx + 1]
                accumulated_warnings.append(
                    f"{extractor.name} 실패로 {next_extractor.name} 폴백을 사용했습니다: {res.summary}"
                )
                if ext == ".hwpx" and args.mode == "both" and next_extractor.name == "builtin_office":
                    accumulated_warnings.append("CLI 실패로 PDF 없이 내장 XML 텍스트만 추출했습니다.")
                continue
            res.warnings = accumulated_warnings + res.warnings
            final_res = res
    except ExtractSecurityError as exc:
        final_res = ExtractResult(
            status="error",
            input_path=str(input_path),
            format=ext,
            adapter=current_adapter_name,
            summary=f"보안 경계 위반으로 중단했습니다: {exc}",
            warnings=accumulated_warnings,
        )
    except BoundaryError as exc:
        final_res = ExtractResult(
            status="unsupported",
            input_path=str(input_path),
            format=ext,
            adapter=current_adapter_name,
            summary=str(exc),
            warnings=accumulated_warnings,
        )
    except Exception as exc:  # noqa: BLE001
        final_res = ExtractResult(
            status="error",
            input_path=str(input_path),
            format=ext,
            adapter=current_adapter_name,
            summary=f"추출 중 예외 발생: {exc}",
            warnings=accumulated_warnings,
        )
    finally:
        if final_res is None or final_res.status != "ok":
            if active_out_dir is not None:
                shutil.rmtree(active_out_dir, ignore_errors=True)
            if final_res is not None:
                final_res.out_dir = None

    assert final_res is not None
    _emit(final_res.to_dict(), args.json, _render_extract_text(final_res))
    return final_res.exit_code()


def _cmd_cleanup(args: argparse.Namespace) -> int:
    ok, detail = safe_cleanup_dir(Path(args.temp_dir), REPO_ROOT)
    if not ok:
        _emit({"status": "error", "summary": detail}, args.json, [f"[오류] {detail}"])
        return EXIT_USAGE
    _emit({"status": "ok", "removed": detail}, args.json, [f"삭제 완료: {detail}"])
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="job_manager 공용 로컬 특수 포맷 진단·추출·정리 CLI")
    sub = ap.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="지원 포맷·외부 CLI 탐지 상태와 잔존 임시 폴더를 진단한다")
    p_doc.add_argument("--json", action="store_true", help="JSON 형식으로 출력한다")

    p_ins = sub.add_parser("inspect", help="파일 포맷·어댑터·가용성 및 .zip 내부 목록을 조회한다")
    p_ins.add_argument("input_file", help="조사할 원본 파일 경로")
    p_ins.add_argument("--mode", choices=("auto", "text", "visual", "both"), default="auto")
    p_ins.add_argument("--json", action="store_true", help="JSON 형식으로 출력한다")

    p_ext = sub.add_parser("extract", help="OS 임시 폴더로 텍스트·메타·미리보기 또는 .zip을 안전 추출한다")
    p_ext.add_argument("input_file", help="추출할 원본 파일 경로")
    p_ext.add_argument("--mode", choices=("auto", "text", "visual", "both"), default="auto")
    p_ext.add_argument("--entry", action="append", help=".zip 내부 선택 추출 vpath(정확 일치 또는 dir/ 접두사)")
    p_ext.add_argument("--ext", help=".zip 내부 선택 추출 확장자 쉼표 목록(예: .md,.txt,.pdf)")
    p_ext.add_argument("--json", action="store_true", help="JSON 형식으로 출력한다")

    p_cln = sub.add_parser("cleanup", help="3중 검증을 통과한 추출 임시 폴더만 안전하게 삭제한다")
    p_cln.add_argument("temp_dir", help="삭제할 job-manager-extract-* 임시 폴더 경로")
    p_cln.add_argument("--json", action="store_true", help="JSON 형식으로 출력한다")
    return ap


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")
    ap = build_parser()
    args = ap.parse_args(argv)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "inspect":
        return _cmd_inspect(args)
    if args.command == "extract":
        return _cmd_extract(args)
    if args.command == "cleanup":
        return _cmd_cleanup(args)
    return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
