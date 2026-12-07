"""job_manager 대규모 채용시장 0토큰 정형 사이드카·필터·What-if·Map-Reduce CLI.

서브커맨드 9종:
  me-digest | ingest | filter | what-if | plan-batches | save-map | merge-run | export-promotion-bundle | link-wiki

종료 코드: 0 정상, 1 실행·데이터 손상·스키마 오류, 2 인자·경로 경계 위반
"""
from __future__ import annotations

import sys

sys.dont_write_bytecode = True

import argparse
import json
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from market_tools import (  # noqa: E402
    EXIT_ERROR,
    EXIT_OK,
    EXIT_USAGE,
    VALID_LENSES,
    MarketError,
    MarketStore,
    PathBoundaryError,
    atomic_write_json,
    compute_me_digest,
    ensure_safe_input_file,
    export_promotion_bundle,
    ingest_data,
    link_wiki,
    load_filter_profile,
    load_in_scope_company_ids,
    merge_run,
    plan_batches,
    resolve_project_subpath,
    run_filter,
    save_map_response,
    simulate_what_if,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _emit(payload: dict[str, Any], as_json: bool, text_lines: list[str]) -> None:
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for line in text_lines:
            print(line)


def _read_input_text(input_path: str | None, use_stdin: bool) -> str:
    if bool(input_path) == bool(use_stdin):
        raise PathBoundaryError("--input 또는 --stdin 중 정확히 하나를 지정해야 합니다.")
    if use_stdin:
        return sys.stdin.read()
    safe_file = ensure_safe_input_file(str(input_path))
    return safe_file.read_text(encoding="utf-8")


def _project_root(args: argparse.Namespace) -> Path:
    if getattr(args, "project", None):
        p = Path(args.project)
        if not p.exists() or not p.is_dir():
            raise PathBoundaryError(f"--project 경로가 유효한 디렉터리가 아닙니다: {args.project}")
        return p.resolve()
    return REPO_ROOT


def _cmd_me_digest(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    me_dir = resolve_project_subpath(proj, "career", args.me_dir)
    res = compute_me_digest(me_dir)
    _emit(
        res,
        args.json,
        [f"me_digest={res['me_digest']} (files={res['file_count']})"],
    )
    return EXIT_OK


def _cmd_ingest(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    raw_text = _read_input_text(args.input, args.stdin)
    res = ingest_data(market_dir, raw_text, fmt=args.format, as_of=args.as_of)
    _emit(
        res,
        args.json,
        [
            f"적재 완료 ({res['format']}, 기준일 {res['as_of']}): "
            f"회사 +{res['companies_added']}/병합 {res['companies_merged']}, "
            f"공고 +{res['postings_added']}/병합 {res['postings_merged']}, "
            f"스냅샷 +{res['snapshots_added']}/갱신 {res['snapshots_updated']}, "
            f"만료 아카이브 {res['expired_archived']}"
        ],
    )
    return EXIT_OK


def _resolve_scope(args: argparse.Namespace) -> set[str] | None:
    scope_file: Path | None = None
    if getattr(args, "in_scope_file", None):
        scope_file = ensure_safe_input_file(args.in_scope_file)
    return load_in_scope_company_ids(
        company_ids_arg=getattr(args, "company_ids", None),
        in_scope_file=scope_file,
    )


def _cmd_filter(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    profile_path = resolve_project_subpath(proj, "career", args.profile)
    me_dir = resolve_project_subpath(proj, "career", args.me_dir) if args.me_dir else None
    out_path = (
        resolve_project_subpath(proj, "career/tailored/decisions", args.out)
        if args.out
        else None
    )

    store = MarketStore.load(market_dir)
    profile = load_filter_profile(profile_path)
    in_scope = _resolve_scope(args)

    res = run_filter(
        store,
        profile,
        phase=args.phase,
        as_of=args.as_of,
        me_dir=me_dir,
        in_scope_company_ids=in_scope,
        snapshot_max_age_days=args.snapshot_max_age_days,
        pre_research_threshold=args.pre_research_threshold,
    )
    if out_path is not None:
        atomic_write_json(out_path, res)

    lines = [
        f"필터({res['phase']}, 기준일 {res['as_of']}): "
        f"통과 {len(res['passed'])} / 조건부 {len(res['conditional'])} / "
        f"소거 {len(res['disqualified'])} / 만료 {len(res['archived'])} "
        f"(생존 기업 {len(res['surviving_company_ids'])}곳)"
    ]
    if res["stale_profile_warning"]:
        lines.append(f"[경고] {res['stale_profile_warning']}")
    if res["unmatched_condition_keys"]:
        lines.append(f"[미매칭 키] {', '.join(res['unmatched_condition_keys'])}")
    if res["needs_pre_research_narrowing"]:
        lines.append(
            f"[사전 압축 권장] 생존 기업 {len(res['surviving_company_ids'])}곳 > 임계치 {res['pre_research_threshold']}"
        )
    _emit(res, args.json, lines)
    return EXIT_OK


def _cmd_what_if(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    profile_path = resolve_project_subpath(proj, "career", args.profile)
    me_dir = resolve_project_subpath(proj, "career", args.me_dir) if args.me_dir else None
    store = MarketStore.load(market_dir)
    profile = load_filter_profile(profile_path)
    in_scope = _resolve_scope(args)

    res = simulate_what_if(
        store,
        profile,
        phase=args.phase,
        as_of=args.as_of,
        me_dir=me_dir,
        in_scope_company_ids=in_scope,
        snapshot_max_age_days=args.snapshot_max_age_days,
        set_facts=args.set_fact,
        add_fact_items=args.add_fact_item,
        clear_fact_absents=args.clear_fact_absent,
        drop_conditions=args.drop_condition,
    )
    lines = [
        f"What-if ({res['phase']}, 기준일 {res['as_of']}): 새로 열리는 공고 {res['newly_unlocked_count']}건"
    ]
    for item in res["newly_unlocked"]:
        lines.append(
            f"- {item['company_name']} / {item['title']} ({item['from_bucket']} → {item['to_bucket']})"
        )
    _emit(res, args.json, lines)
    return EXIT_OK


def _cmd_plan_batches(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    run_dir = resolve_project_subpath(proj, "career/tailored/decisions", args.run_dir)
    if not args.filter_output and not args.company_ids:
        raise PathBoundaryError("plan-batches는 --filter-output 또는 --company-ids 중 하나 이상이 필요합니다.")

    cids: list[str] | None = None
    if args.filter_output:
        fpath = ensure_safe_input_file(args.filter_output)
        try:
            fobj = json.loads(fpath.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise MarketError(f"--filter-output JSON 손상: {exc}") from exc
        if not isinstance(fobj, dict) or not isinstance(fobj.get("surviving_company_ids"), list):
            raise MarketError("--filter-output에는 surviving_company_ids 리스트가 필요합니다.")
        cids = [str(x).strip() for x in fobj["surviving_company_ids"] if str(x).strip()]

    if args.company_ids:
        arg_ids = [x.strip() for x in args.company_ids.split(",") if x.strip()]
        if cids is None:
            cids = arg_ids
        else:
            arg_set = set(arg_ids)
            cids = [cid for cid in cids if cid in arg_set]

    store = MarketStore.load(market_dir)
    res = plan_batches(
        run_dir,
        store,
        cids or [],
        run_id=args.run_id,
        as_of=args.as_of,
    )
    _emit(
        res,
        args.json,
        [
            f"배치 계획({res['run_id']}): mode={res['mode']}, 기업 {res['company_count']}곳, 배치 {len(res['batches'])}개"
        ],
    )
    return EXIT_OK


def _cmd_save_map(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    run_dir = resolve_project_subpath(proj, "career/tailored/decisions", args.run_dir)
    raw_text = _read_input_text(args.input, args.stdin)
    store = MarketStore.load(market_dir)
    res = save_map_response(
        run_dir,
        store,
        lens=args.lens,
        batch_index=args.batch,
        raw_text=raw_text,
        as_of=args.as_of,
    )
    lines = [
        f"Map 저장 완료: {res['saved_path']} (항목 {res['item_count']}건, 강등 경고 {len(res['demotion_warnings'])}건)"
    ]
    for w in res["demotion_warnings"]:
        lines.append(f"[강등 경고] {w}")
    _emit(res, args.json, lines)
    return EXIT_OK


def _cmd_merge_run(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    run_dir = resolve_project_subpath(proj, "career/tailored/decisions", args.run_dir)
    filter_output: dict[str, Any] | None = None
    if args.filter_output:
        fpath = ensure_safe_input_file(args.filter_output)
        try:
            loaded_fo = json.loads(fpath.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise MarketError(f"--filter-output JSON 손상: {exc}") from exc
        if not isinstance(loaded_fo, dict):
            raise MarketError("--filter-output 최상위 JSON은 객체(dict)여야 합니다.")
        filter_output = loaded_fo

    store = MarketStore.load(market_dir)
    res = merge_run(
        run_dir,
        store,
        filter_output=filter_output,
        reduce_threshold=args.reduce_threshold,
        as_of=args.as_of,
    )
    c = res["counts"]
    lines = [
        f"병합 완료({res['run_id']}): clean_pass={c['clean_pass']} / lens_conflict={c['lens_conflict']} / red_flag_eliminated={c['red_flag_eliminated']} "
        f"(누락 배치 {len(res['missing_batches'])}, 오류 파일 {len(res['invalid_files'])}, 2단 Reduce={res['needs_second_stage_reduce']})"
    ]
    _emit(res, args.json, lines)
    return EXIT_OK


def _cmd_export_bundle(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    res = export_promotion_bundle(market_dir, args.company_id, as_of=args.as_of)
    lines = [f"승격 초안 번들 {res['exported_count']}건 생성:"]
    for b in res["bundles"]:
        lines.append(f"- {b['company_id']}: {b['bundle_path']}")
    _emit(res, args.json, lines)
    return EXIT_OK


def _cmd_link_wiki(args: argparse.Namespace) -> int:
    proj = _project_root(args)
    market_dir = resolve_project_subpath(proj, "career", args.market_dir)
    res = link_wiki(
        market_dir,
        args.company_id,
        args.wiki_ref,
        project_root=proj,
        check_exists=args.check_exists,
        as_of=args.as_of,
    )
    _emit(
        res,
        args.json,
        [f"wiki_ref 연결 완료: {res['company_id']} → {res['wiki_ref']}"],
    )
    return EXIT_OK


def _add_common_flags(p: argparse.ArgumentParser, *, with_as_of: bool = True) -> None:
    p.add_argument("--project", default=None, help="프로젝트 루트 경로 (기본 저장소 루트)")
    p.add_argument("--json", action="store_true", help="JSON 형식으로 출력")
    if with_as_of:
        p.add_argument("--as-of", default=None, help="기준일 YYYY-MM-DD (기본 오늘)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="market_pipeline.py",
        description="대규모 채용시장 0토큰 사이드카·필터·What-if·Map-Reduce CLI",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_md = sub.add_parser("me-digest", help="career/me/ 결정론적 SHA-256 지문 계산")
    _add_common_flags(p_md, with_as_of=False)
    p_md.add_argument("--me-dir", default="career/me", help="career/me 디렉터리 경로")
    p_md.set_defaults(func=_cmd_me_digest)

    p_ing = sub.add_parser("ingest", help="JSON 또는 CSV/TSV 시장 데이터 적재·병합")
    _add_common_flags(p_ing)
    p_ing.add_argument("--input", default=None, help="입력 파일 경로")
    p_ing.add_argument("--stdin", action="store_true", help="표준 입력에서 읽기")
    p_ing.add_argument("--format", choices=["json", "csv"], default="json", help="입력 포맷")
    p_ing.add_argument("--market-dir", default="career/market", help="시장 사이드카 디렉터리")
    p_ing.set_defaults(func=_cmd_ingest)

    for cmd_name, handler in (("filter", _cmd_filter), ("what-if", _cmd_what_if)):
        pf = sub.add_parser(cmd_name, help="5축 직교 0토큰 필터" if cmd_name == "filter" else "범용 자격·조건 What-if")
        _add_common_flags(pf)
        pf.add_argument("--profile", required=True, help="filter-profile.json 경로")
        pf.add_argument("--phase", choices=["pre_research", "post_research"], default="pre_research")
        pf.add_argument("--market-dir", default="career/market")
        pf.add_argument("--me-dir", default="career/me")
        pf.add_argument("--company-ids", default=None, help="쉼표 구분 대상 company_id 목록")
        pf.add_argument("--in-scope-file", default=None, help="대상 company_id 파일(JSON/평문)")
        pf.add_argument("--snapshot-max-age-days", type=int, default=90, help="스냅샷 캐시 유효 일수 (0=무제한)")
        if cmd_name == "filter":
            pf.add_argument("--pre-research-threshold", type=int, default=20)
            pf.add_argument("--out", default=None, help="필터 결과 JSON 저장 경로")
        else:
            pf.add_argument("--set-fact", action="append", default=[], help="key=value[|valid_until=YYYY-MM-DD]")
            pf.add_argument("--add-fact-item", action="append", default=[], help="key=item")
            pf.add_argument("--clear-fact-absent", action="append", default=[], help="confirmed_absent 해제할 key")
            pf.add_argument("--drop-condition", action="append", default=[], help="해제할 candidate_condition id")
        pf.set_defaults(func=handler)

    p_pb = sub.add_parser("plan-batches", help="3단 규모 게이트 균등 배치 계획 및 슬라이스 생성")
    _add_common_flags(p_pb)
    p_pb.add_argument("--run-dir", required=True, help="실행 디렉터리 (career/tailored/decisions/runs/{run_id})")
    p_pb.add_argument("--run-id", default=None, help="실행 ID (생략 시 --run-dir 폴더명)")
    p_pb.add_argument("--market-dir", default="career/market")
    p_pb.add_argument("--filter-output", default=None, help="filter --out 결과 JSON 파일")
    p_pb.add_argument("--company-ids", default=None, help="쉼표 구분 company_id 목록")
    p_pb.set_defaults(func=_cmd_plan_batches)

    p_sm = sub.add_parser("save-map", help="읽기 전용 Map 워커 JSON 응답 검증 및 원자적 저장")
    _add_common_flags(p_sm)
    p_sm.add_argument("--run-dir", required=True)
    p_sm.add_argument("--market-dir", default="career/market")
    p_sm.add_argument("--lens", required=True, choices=list(VALID_LENSES))
    p_sm.add_argument("--batch", required=True, type=int, help="1-기반 배치 번호")
    p_sm.add_argument("--input", default=None, help="Map 응답 JSON 파일(저장소 밖 OS 임시 경로 허용)")
    p_sm.add_argument("--stdin", action="store_true", help="표준 입력에서 읽기")
    p_sm.set_defaults(func=_cmd_save_map)

    p_mr = sub.add_parser("merge-run", help="완료된 Map 응답 0토큰 병합·MECE 3버킷·2단 Reduce 판정")
    _add_common_flags(p_mr)
    p_mr.add_argument("--run-dir", required=True)
    p_mr.add_argument("--market-dir", default="career/market")
    p_mr.add_argument("--filter-output", default=None, help="1-gap 추출용 filter 결과 JSON")
    p_mr.add_argument("--reduce-threshold", type=int, default=12)
    p_mr.set_defaults(func=_cmd_merge_run)

    p_exp = sub.add_parser("export-promotion-bundle", help="정식 위키 승격용 비-.md(.bundle.txt) 초안 번들 생성")
    _add_common_flags(p_exp)
    p_exp.add_argument("--market-dir", default="career/market")
    p_exp.add_argument("--company-id", action="append", required=True, help="승격 대상 company_id (반복 가능)")
    p_exp.set_defaults(func=_cmd_export_bundle)

    p_lw = sub.add_parser("link-wiki", help="정식 승격 완료 회사의 wiki_ref 연결")
    _add_common_flags(p_lw)
    p_lw.add_argument("--market-dir", default="career/market")
    p_lw.add_argument("--company-id", required=True)
    p_lw.add_argument("--wiki-ref", required=True, help="career/things/...md 상대 경로")
    p_lw.add_argument("--check-exists", action="store_true", help="대상 .md 파일 실존 여부 확인")
    p_lw.set_defaults(func=_cmd_link_wiki)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
        return int(args.func(args))
    except PathBoundaryError as exc:
        print(f"[경로/인자 오류] {exc}", file=sys.stderr)
        return EXIT_USAGE
    except MarketError as exc:
        print(f"[데이터/스키마 오류] {exc}", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
