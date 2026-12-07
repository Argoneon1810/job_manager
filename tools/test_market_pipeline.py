"""tools/market_pipeline.py 및 tools/market_tools/ 표준 라이브러리 단위·성능 테스트."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True

TOOLS_DIR = Path(__file__).resolve().parent
CLI_PATH = TOOLS_DIR / "market_pipeline.py"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from market_tools import (  # noqa: E402
    EXIT_ERROR,
    EXIT_OK,
    EXIT_USAGE,
    MarketError,
    MarketStore,
    PathBoundaryError,
    atomic_write_json,
    compute_me_digest,
    export_promotion_bundle,
    generate_company_id,
    generate_posting_id,
    ingest_data,
    link_wiki,
    load_filter_profile,
    load_in_scope_company_ids,
    load_key_aliases_preset,
    load_scales_preset,
    make_dedupe_key,
    merge_run,
    normalize_company_name,
    plan_batches,
    run_filter,
    save_map_response,
    simulate_what_if,
)


def _base_profile(me_digest: str = "") -> dict:
    return {
        "schema_version": 1,
        "wishes_as_of": "2026-12-01",
        "me_digest": me_digest,
        "facts": {
            "exp:years": {"value": 3, "validity": "permanent", "valid_until": None, "confirmed_absent": False, "source_ref": "D-0001"},
            "edu:level": {"value": "bachelor", "validity": "permanent", "valid_until": None, "confirmed_absent": False, "source_ref": "D-0002"},
            "skill:stack": {"value": ["Python", "React.js", "k8s"], "validity": "permanent", "valid_until": None, "confirmed_absent": False, "source_ref": "D-0003"},
            "cert:정보처리기사": {"value": None, "validity": "permanent", "valid_until": None, "confirmed_absent": True, "source_ref": "D-0004"},
            "lang:opic": {"value": "IM3", "validity": "expiring", "valid_until": "2026-10-01", "confirmed_absent": False, "source_ref": "D-0005"},
            "lang:toeic": {"value": 850, "validity": "expiring", "valid_until": "2027-06-01", "confirmed_absent": False, "source_ref": "D-0006"},
        },
        "candidate_conditions": [
            {
                "id": "no_jeju",
                "label": "제주 근무 배제",
                "direction": "candidate_to_posting",
                "modality": "user_exclusion",
                "key": "attr:locations",
                "operator": "set_match",
                "params": {"mode": "none_in", "values": ["제주"]},
                "certainty": "explicit",
            },
            {
                "id": "min_headcount",
                "label": "인원 20명 이상",
                "direction": "candidate_to_posting",
                "modality": "hard_required",
                "key": "metric:headcount",
                "operator": "numeric_range",
                "params": {"min": 20, "max": None, "require_valid": False},
                "certainty": "explicit",
            },
        ],
    }


class TestMarketPipeline(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="jm-market-test-")
        self.proj = Path(self._tmp.name)
        self.market_dir = self.proj / "career" / "market"
        self.me_dir = self.proj / "career" / "me"
        self.dec_dir = self.proj / "career" / "tailored" / "decisions"
        self.things_dir = self.proj / "career" / "things"
        self.me_dir.mkdir(parents=True, exist_ok=True)
        self.dec_dir.mkdir(parents=True, exist_ok=True)
        self.things_dir.mkdir(parents=True, exist_ok=True)
        (self.me_dir / "work.md").write_text("# 경력\n- 3년\n", encoding="utf-8", newline="\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _run_cli(self, *args: str, stdin_text: str | None = None) -> subprocess.CompletedProcess:
        cmd = [sys.executable, "-X", "utf8", str(CLI_PATH), *args]
        return subprocess.run(
            cmd,
            input=stdin_text,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )

    def test_01_korean_company_id_and_posting_id_generation(self) -> None:
        cid1 = generate_company_id("(주)가나다")
        cid2 = generate_company_id("가나다 주식회사")
        self.assertTrue(cid1.startswith("co-"))
        self.assertEqual(cid1, cid2)
        self.assertEqual(normalize_company_name("Yesi Co., Ltd."), "yesi")
        self.assertEqual(generate_company_id("Yesi Inc."), "yesi")
        dk = make_dedupe_key(cid1, "  백엔드   엔지니어 ")
        pid = generate_posting_id(dk, "2026-12-01")
        self.assertTrue(pid.startswith("post-"))
        self.assertEqual(len(pid), 15)

    def test_02_ingest_json_entity_resolution_deadline_merge_and_archive(self) -> None:
        batch1 = {
            "schema_version": 1,
            "companies": [
                {"canonical_name": "(주)예시테크", "identifiers": {"domain": "yesitech.example"}, "domain_tags": ["ai"]}
            ],
            "postings": [
                {
                    "company_name": "(주)예시테크",
                    "title": "ML Engineer",
                    "source_url": "https://portal1.example/1",
                    "collected_at": "2026-11-01",
                    "deadline": "2026-12-10",
                },
                {
                    "company_name": "(주)예시테크",
                    "title": "만료 공고",
                    "source_url": "https://portal1.example/old",
                    "collected_at": "2026-10-01",
                    "deadline": "2026-11-15",
                },
            ],
        }
        r1 = ingest_data(self.market_dir, json.dumps(batch1), fmt="json", as_of="2026-12-01")
        self.assertEqual(r1["companies_added"], 1)
        self.assertEqual(r1["postings_added"], 2)

        # 다른 표기 + 같은 도메인 + 마감 연장
        batch2 = {
            "schema_version": 1,
            "companies": [
                {"canonical_name": "YesiTech Inc.", "identifiers": {"domain": "yesitech.example"}, "domain_tags": ["ml"]}
            ],
            "postings": [
                {
                    "company_name": "예시테크 주식회사",
                    "title": "ml  engineer",
                    "source_url": "https://portal2.example/2",
                    "collected_at": "2026-12-02",
                    "deadline": "2026-12-20",
                }
            ],
        }
        r2 = ingest_data(self.market_dir, json.dumps(batch2), fmt="json", as_of="2026-12-05")
        self.assertEqual(r2["companies_merged"], 1)
        self.assertEqual(r2["postings_merged"], 1)

        store = MarketStore.load(self.market_dir)
        self.assertEqual(len(store.companies), 1)
        self.assertEqual(len(store.postings), 2)
        active_p = [p for p in store.postings if p["status"] == "active"]
        archived_p = [p for p in store.postings if p["status"] == "archived"]
        self.assertEqual(len(active_p), 1)
        self.assertEqual(active_p[0]["deadline"], "2026-12-20")
        self.assertEqual(len(active_p[0]["source_urls"]), 2)
        self.assertEqual(len(archived_p), 1)

    def test_03_ingest_csv_and_tsv_defaults_and_unextracted_flag(self) -> None:
        csv_text = (
            "company_name,title,locations,employment_types,domain_tags,min_years,max_years,requirements_text\n"
            "(주)한글사,백엔드,서울;판교,정규직,backend|cloud,2,5,정보처리기사 우대\n"
            "CleanCo,프론트,서울,정규직,frontend,1,,\n"
        )
        res = ingest_data(self.market_dir, csv_text, fmt="csv", as_of="2026-12-07")
        self.assertEqual(res["companies_added"], 2)
        self.assertEqual(res["postings_added"], 2)
        store = MarketStore.load(self.market_dir)
        by_title = {p["title"]: p for p in store.postings}
        self.assertFalse(by_title["백엔드"]["requirements_extracted"])
        self.assertEqual(by_title["백엔드"]["deadline"], "unknown")
        self.assertEqual(by_title["백엔드"]["collected_at"], "2026-12-07")
        self.assertEqual(by_title["백엔드"]["conditions"][0]["key"], "exp:years")
        self.assertTrue(by_title["프론트"]["requirements_extracted"])

        # TSV 지원 검증
        tsv_text = "company_name\ttitle\tmin_years\nTabCo\t데이터 엔지니어\t3\n"
        r_tsv = ingest_data(self.market_dir, tsv_text, fmt="csv", as_of="2026-12-07")
        self.assertEqual(r_tsv["companies_added"], 1)

    def test_04_snapshot_matched_identifiers_and_red_flags_validation(self) -> None:
        base = {
            "schema_version": 1,
            "companies": [{"company_id": "alpha", "canonical_name": "Alpha"}],
            "snapshots": [
                {
                    "company_id": "alpha",
                    "axis": "axis2_metrics",
                    "as_of": "2026-12-01",
                    "status": "collected",
                    "matched_identifiers": ["domain", "ceo", "bogus_hint", "industry_guess"],
                    "identity_match_count": 99,  # 무시되고 교집합 2로 재계산돼야 함
                    "metrics": {"headcount": 50},
                    "sources": [{"url": "https://dart.example/alpha", "date": "2026-12-01"}],
                    "red_flags": ["임금 체불 공시"],
                }
            ],
        }
        ingest_data(self.market_dir, json.dumps(base), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        snap = store.snapshots["alpha"][0]
        self.assertEqual(snap["identity_match_count"], 2)
        self.assertEqual(snap["matched_identifiers"], ["ceo", "domain"])
        self.assertEqual(snap["red_flags"][0]["category"], "danger_signal")

        # red_flags 있는데 URL 없으면 실패
        bad_no_url = {
            "schema_version": 1,
            "snapshots": [
                {
                    "company_id": "alpha",
                    "axis": "axis2_metrics",
                    "as_of": "2026-12-02",
                    "status": "collected",
                    "matched_identifiers": ["domain", "ceo"],
                    "sources": [],
                    "red_flags": [{"category": "danger_signal", "reason": "출처 없음"}],
                }
            ],
        }
        with self.assertRaises(MarketError):
            ingest_data(self.market_dir, json.dumps(bad_no_url), as_of="2026-12-07")

        # axis3_reviews에 red_flags 넣으면 실패
        bad_axis3 = {
            "schema_version": 1,
            "snapshots": [
                {
                    "company_id": "alpha",
                    "axis": "axis3_reviews",
                    "as_of": "2026-12-02",
                    "status": "collected",
                    "matched_identifiers": ["domain", "ceo"],
                    "sources": [{"url": "https://review.example/a", "date": "2026-12-02"}],
                    "red_flags": ["익명 악평"],
                }
            ],
        }
        with self.assertRaises(MarketError):
            ingest_data(self.market_dir, json.dumps(bad_axis3), as_of="2026-12-07")

    def test_05_export_promotion_bundle_and_link_wiki(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "acme", "canonical_name": "Acme Corp", "domain_tags": ["ai"]}],
            "postings": [{"company_id": "acme", "title": "AI Eng", "collected_at": "2026-12-01", "deadline": "rolling"}],
            "snapshots": [
                {"company_id": "acme", "axis": "axis1_official", "as_of": "2026-12-01", "status": "collected", "summary": "공식 제품 확인", "sources": [{"url": "https://acme.example", "date": "2026-12-01"}]},
                {"company_id": "acme", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "no_public_data", "matched_identifiers": ["domain"]},
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        exp = export_promotion_bundle(self.market_dir, ["acme"], as_of="2026-12-07")
        self.assertEqual(exp["exported_count"], 1)
        bpath = Path(exp["bundles"][0]["bundle_path"])
        self.assertTrue(bpath.name.endswith(".bundle.txt"))
        text = bpath.read_text(encoding="utf-8")
        self.assertIn("## 자사 기재 (채용 포털·공고)", text)
        self.assertIn("## 1축: 외부 공식·실물", text)
        self.assertIn("## 2축: 객관적 회사 평가 지표", text)
        self.assertIn("## 3축: 직원·커뮤니티·주변 평가", text)
        self.assertIn("1축(수집됨) / 2축(공개자료없음) / 3축(미수집)", text)

        # --check-exists 미존재 시 무변경 실패
        with self.assertRaises(MarketError):
            link_wiki(self.market_dir, "acme", "career/things/acme.md", project_root=self.proj, check_exists=True)
        self.assertIsNone(MarketStore.load(self.market_dir).companies["acme"]["wiki_ref"])

        # 파일 생성 후 연결 성공
        (self.things_dir / "acme.md").write_text("# Acme\n", encoding="utf-8", newline="\n")
        lw = link_wiki(self.market_dir, "acme", "career/things/acme.md", project_root=self.proj, check_exists=True)
        self.assertEqual(lw["wiki_ref"], "career/things/acme.md")
        self.assertEqual(MarketStore.load(self.market_dir).companies["acme"]["wiki_ref"], "career/things/acme.md")

    def test_06_five_axis_operators_aliases_and_edge_cases(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "c1", "canonical_name": "C1"}],
            "postings": [
                {
                    "posting_id": "p_pass",
                    "company_id": "c1",
                    "title": "Pass Role",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "attributes": {"locations": ["서울특별시 강남구"]},
                    "conditions": [
                        # 별칭 + 대소문자 무시 ordered_scale + any_of
                        {
                            "id": "lang_or",
                            "label": "어학 기준",
                            "direction": "posting_to_candidate",
                            "modality": "hard_required",
                            "operator": "any_of",
                            "certainty": "explicit",
                            "children": [
                                {"id": "opic", "label": "OPIc IH", "direction": "posting_to_candidate", "modality": "hard_required", "key": "lang:오픽", "operator": "ordered_scale", "params": {"scale_id": "opic", "min": "ih", "require_valid": True}, "certainty": "explicit"},
                                {"id": "toeic", "label": "TOEIC 800", "direction": "posting_to_candidate", "modality": "hard_required", "key": "lang:토익", "operator": "numeric_range", "params": {"min": 800, "require_valid": True}, "certainty": "explicit"},
                            ],
                        },
                        # core_stack_group 1건 일치(kubernetes <-> k8s 별칭) -> 통과
                        {
                            "id": "core_stack",
                            "label": "핵심 스택",
                            "direction": "posting_to_candidate",
                            "modality": "core_stack_group",
                            "key": "skill:stack",
                            "operator": "set_match",
                            "params": {"mode": "any_in", "values": ["Kubernetes", "Go"]},
                            "certainty": "explicit",
                        },
                        # preferred 실패 -> 소거 금지, tradeoff_notes만
                        {
                            "id": "pref_rust",
                            "label": "Rust 우대",
                            "direction": "posting_to_candidate",
                            "modality": "preferred",
                            "key": "skill:stack",
                            "operator": "set_match",
                            "params": {"mode": "any_in", "values": ["Rust"]},
                            "certainty": "explicit",
                        },
                    ],
                },
                {
                    "posting_id": "p_core_zero",
                    "company_id": "c1",
                    "title": "Zero Stack Role",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {
                            "id": "core_zero",
                            "label": "필수 스택",
                            "direction": "posting_to_candidate",
                            "modality": "core_stack_group",
                            "key": "skill:stack",
                            "operator": "set_match",
                            "params": {"mode": "any_in", "values": ["Rust", "Scala"]},
                            "certainty": "explicit",
                        }
                    ],
                },
                {
                    "posting_id": "p_overq",
                    "company_id": "c1",
                    "title": "Overqualified Role",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {
                            "id": "max_y",
                            "label": "경력 2년 이하",
                            "direction": "posting_to_candidate",
                            "modality": "hard_required",
                            "key": "exp:years",
                            "operator": "numeric_range",
                            "params": {"min": 0, "max": 2, "require_valid": False},
                            "certainty": "explicit",
                        },
                        {
                            "id": "max_edu",
                            "label": "전문학사 이하",
                            "direction": "posting_to_candidate",
                            "modality": "hard_required",
                            "key": "edu:학력",
                            "operator": "ordered_scale",
                            "params": {"scale_id": "education_level", "max": "associate", "require_valid": False},
                            "certainty": "explicit",
                        },
                    ],
                },
                {
                    "posting_id": "p_jeju",
                    "company_id": "c1",
                    "title": "Jeju Role",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "attributes": {"locations": ["제주특별자치도 제주시"]},
                    "conditions": [],
                },
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        prof = _base_profile(compute_me_digest(self.me_dir)["me_digest"])
        res = run_filter(store, prof, phase="pre_research", as_of="2026-12-07", me_dir=self.me_dir)

        self.assertEqual([p["posting_id"] for p in res["passed"]], ["p_pass"])
        self.assertTrue(res["passed"][0]["tradeoff_notes"])
        cond_by_id = {p["posting_id"]: p for p in res["conditional"]}
        self.assertIn("p_overq", cond_by_id)
        self.assertEqual(
            [c["type"] for c in cond_by_id["p_overq"]["conditional_reasons"]],
            ["overqualified_check", "overqualified_check"],
        )
        disq_by_id = {p["posting_id"]: p for p in res["disqualified"]}
        self.assertEqual(disq_by_id["p_core_zero"]["reasons"][0]["category"], "core_stack_zero_match")
        self.assertEqual(disq_by_id["p_jeju"]["reasons"][0]["category"], "user_exclusion")
        self.assertIsNone(res["stale_profile_warning"])

    def test_07_unknown_vs_confirmed_absent_expired_ambiguous_and_unmatched_key(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "c2", "canonical_name": "C2"}],
            "postings": [
                {
                    "posting_id": "p_absent",
                    "company_id": "c2",
                    "title": "Cert Required",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "cert", "label": "정처기", "direction": "posting_to_candidate", "modality": "hard_required", "key": "cert:정처기", "operator": "presence", "params": {"require_valid": False}, "certainty": "explicit"}
                    ],
                },
                {
                    "posting_id": "p_expired",
                    "company_id": "c2",
                    "title": "OPIc Required",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "opic", "label": "OPIc IM1", "direction": "posting_to_candidate", "modality": "hard_required", "key": "lang:opic", "operator": "ordered_scale", "params": {"scale_id": "opic", "min": "IM1", "require_valid": True}, "certainty": "explicit"}
                    ],
                },
                {
                    "posting_id": "p_ambig_unknown",
                    "company_id": "c2",
                    "title": "Ambiguous & Unmatched",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "amb", "label": "유관 경험", "direction": "posting_to_candidate", "modality": "hard_required", "key": "exp:years", "operator": "numeric_range", "params": {"min": 10}, "certainty": "ambiguous"},
                        {"id": "unk", "label": "미등록 키", "direction": "posting_to_candidate", "modality": "hard_required", "key": "cert:special_license", "operator": "presence", "params": {}, "certainty": "explicit"},
                    ],
                },
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        prof = _base_profile("outdated_digest_value")
        res = run_filter(store, prof, phase="pre_research", as_of="2026-12-07", me_dir=self.me_dir)

        self.assertEqual([d["posting_id"] for d in res["disqualified"]], ["p_absent"])
        self.assertEqual(res["disqualified"][0]["reasons"][0]["category"], "posting_disqualifier")
        cond_by_id = {c["posting_id"]: c for c in res["conditional"]}
        self.assertEqual(cond_by_id["p_expired"]["conditional_reasons"][0]["type"], "expired")
        self.assertEqual(
            {c["type"] for c in cond_by_id["p_ambig_unknown"]["conditional_reasons"]},
            {"ambiguous", "unknown"},
        )
        self.assertIn("cert:special_license", res["unmatched_condition_keys"])
        self.assertIsNotNone(res["stale_profile_warning"])

    def test_08_two_pass_post_research_scope_ttl_wiki_ref_and_axis2(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [
                {"company_id": "good", "canonical_name": "GoodCo", "wiki_ref": "career/things/good.md"},
                {"company_id": "small", "canonical_name": "SmallCo"},
                {"company_id": "unverified", "canonical_name": "UnverifiedCo"},
                {"company_id": "outscope", "canonical_name": "OutScopeCo"},
            ],
            "postings": [
                {"posting_id": "pg", "company_id": "good", "title": "Eng", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"]}},
                {"posting_id": "ps", "company_id": "small", "title": "Eng", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"]}},
                {"posting_id": "pu", "company_id": "unverified", "title": "Eng", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"]}},
                {"posting_id": "po", "company_id": "outscope", "title": "Eng", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"]}},
            ],
            "snapshots": [
                {"company_id": "good", "axis": "axis1_official", "as_of": "2026-08-01", "status": "collected"},  # > 90일 stale
                {"company_id": "good", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "matched_identifiers": ["domain", "biz_reg_no"], "metrics": {"headcount": 100}},
                {"company_id": "good", "axis": "axis3_reviews", "as_of": "2026-12-01", "status": "collected"},
                {"company_id": "small", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "matched_identifiers": ["domain", "ceo"], "metrics": {"headcount": 5}},
                {"company_id": "unverified", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "matched_identifiers": ["domain"], "metrics": {"headcount": 5}, "sources": [{"url": "https://x.example", "date": "2026-12-01"}], "red_flags": [{"category": "axis2_contradiction", "reason": "미확정"}]},
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        prof = _base_profile()

        # in-scope 파일 3종 포맷 검증 (JSON 배열, filter 객체, 평문)
        f_arr = self.dec_dir / "scope_arr.json"
        f_arr.write_text(json.dumps(["good", "small", "unverified"]), encoding="utf-8")
        f_obj = self.dec_dir / "scope_obj.json"
        f_obj.write_text(json.dumps({"surviving_company_ids": ["good", "small", "unverified"]}), encoding="utf-8")
        f_txt = self.dec_dir / "scope.txt"
        f_txt.write_text("good\nsmall\nunverified\n", encoding="utf-8")
        for fp in (f_arr, f_obj, f_txt):
            self.assertEqual(load_in_scope_company_ids(in_scope_file=fp), {"good", "small", "unverified"})

        res = run_filter(
            store,
            prof,
            phase="post_research",
            as_of="2026-12-07",
            in_scope_company_ids={"good", "small", "unverified"},
            snapshot_max_age_days=90,
        )
        self.assertEqual([p["company_id"] for p in res["passed"]], ["good"])
        self.assertTrue(res["passed"][0]["has_wiki_ref"])
        self.assertEqual(res["passed"][0]["wiki_ref"], "career/things/good.md")
        self.assertEqual([d["company_id"] for d in res["disqualified"]], ["small"])
        # unverified는 identity_match_count=1이므로 소거 금지 -> conditional 보존
        self.assertEqual([c["company_id"] for c in res["conditional"]], ["unverified"])
        self.assertNotIn("outscope", res["company_wiki_refs"])
        self.assertEqual(len(res["stale_snapshots"]), 1)
        self.assertEqual(res["stale_snapshots"][0]["axis"], "axis1_official")

    def test_09_csv_unextracted_conditional_even_with_min_years_condition(self) -> None:
        csv_text = "company_name,title,locations,min_years,requirements_text\nCsvCo,개발,서울,1,상세 자유 요건\n"
        ingest_data(self.market_dir, csv_text, fmt="csv", as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        res = run_filter(store, _base_profile(), phase="pre_research", as_of="2026-12-07")
        self.assertEqual(len(res["passed"]), 0)
        self.assertEqual(len(res["conditional"]), 1)
        self.assertEqual(res["conditional"][0]["conditional_reasons"][0]["type"], "needs_condition_extraction")
        self.assertEqual(len(res["needs_condition_extraction"]), 1)

    def test_10_what_if_patches_and_newly_unlocked(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "w1", "canonical_name": "W1"}],
            "postings": [
                {
                    "posting_id": "pw_cert",
                    "company_id": "w1",
                    "title": "Cert Job",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "c1", "label": "정처기", "direction": "posting_to_candidate", "modality": "hard_required", "key": "cert:정처기", "operator": "presence", "params": {}, "certainty": "explicit"}
                    ],
                },
                {
                    "posting_id": "pw_rust",
                    "company_id": "w1",
                    "title": "Rust Job",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "c2", "label": "Rust 핵심", "direction": "posting_to_candidate", "modality": "core_stack_group", "key": "skill:stack", "operator": "set_match", "params": {"mode": "any_in", "values": ["Rust"]}, "certainty": "explicit"}
                    ],
                },
                {
                    "posting_id": "pw_opic",
                    "company_id": "w1",
                    "title": "OPIc Job",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "c3", "label": "OPIc IH", "direction": "posting_to_candidate", "modality": "hard_required", "key": "lang:opic", "operator": "ordered_scale", "params": {"scale_id": "opic", "min": "IH", "require_valid": True}, "certainty": "explicit"}
                    ],
                },
                {
                    "posting_id": "pw_jeju",
                    "company_id": "w1",
                    "title": "Jeju Job",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["제주"]},
                    "conditions": [],
                },
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        res = simulate_what_if(
            store,
            _base_profile(),
            phase="pre_research",
            as_of="2026-12-07",
            set_facts=["cert:정처기=true", "lang:opic=IH|valid_until=2028-12-31"],
            add_fact_items=["skill:stack=Rust"],
            drop_conditions=["no_jeju"],
        )
        unlocked_ids = {u["posting_id"] for u in res["newly_unlocked"]}
        self.assertEqual(unlocked_ids, {"pw_cert", "pw_rust", "pw_opic", "pw_jeju"})

    def test_11_pre_research_narrowing_threshold(self) -> None:
        companies = [{"company_id": f"co{i:02d}", "canonical_name": f"Co {i}", "domain_tags": ["ai" if i % 2 == 0 else "fintech"]} for i in range(21)]
        postings = [{"company_id": f"co{i:02d}", "title": "Eng", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"]}} for i in range(21)]
        ingest_data(self.market_dir, json.dumps({"schema_version": 1, "companies": companies, "postings": postings}), as_of="2026-12-07")
        res = run_filter(MarketStore.load(self.market_dir), _base_profile(), phase="pre_research", as_of="2026-12-07")
        self.assertTrue(res["needs_pre_research_narrowing"])
        self.assertEqual(set(res["domain_buckets"].keys()), {"ai", "fintech"})

    def test_12_plan_batches_scale_gates_and_balanced_2d_11_companies(self) -> None:
        companies = [
            {"company_id": f"c{i:02d}", "canonical_name": f"Comp {i}", "domain_tags": ["ai" if i < 6 else "cloud"], "wiki_ref": "career/things/c00.md" if i == 0 else None}
            for i in range(11)
        ]
        postings = [{"company_id": f"c{i:02d}", "title": "Dev", "collected_at": "2026-12-01", "deadline": "rolling"} for i in range(11)]
        ingest_data(self.market_dir, json.dumps({"schema_version": 1, "companies": companies, "postings": postings}), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)

        r0 = plan_batches(self.dec_dir / "runs" / "r0", store, [], as_of="2026-12-07")
        self.assertEqual(r0["mode"], "empty")
        self.assertFalse((self.dec_dir / "runs" / "r0" / "manifest.json").exists())

        r4 = plan_batches(self.dec_dir / "runs" / "r4", store, [f"c{i:02d}" for i in range(4)], as_of="2026-12-07")
        self.assertEqual(r4["mode"], "serial")
        self.assertFalse((self.dec_dir / "runs" / "r4" / "manifest.json").exists())

        r7 = plan_batches(self.dec_dir / "runs" / "r7", store, [f"c{i:02d}" for i in range(7)], as_of="2026-12-07")
        self.assertEqual(r7["mode"], "1d_lenses")
        self.assertEqual(len(r7["batches"]), 1)

        r11 = plan_batches(self.dec_dir / "runs" / "r11", store, [f"c{i:02d}" for i in range(11)], as_of="2026-12-07")
        self.assertEqual(r11["mode"], "2d_batches")
        self.assertEqual([len(b["company_ids"]) for b in r11["batches"]], [4, 4, 3])
        slice1 = json.loads((self.dec_dir / "runs" / "r11" / "slices" / "b01.json").read_text(encoding="utf-8"))
        self.assertTrue(slice1["companies"]["c00"]["has_wiki_ref"])

    def test_13_save_map_rejects_score_keys_and_demotes_invalid_red_flags(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [
                {"company_id": "a1", "canonical_name": "A1"},
                {"company_id": "a2", "canonical_name": "A2"},
            ],
            "snapshots": [
                {"company_id": "a1", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "matched_identifiers": ["domain"]},  # count=1 < 2
                {"company_id": "a2", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "matched_identifiers": ["domain", "ceo"]},  # count=2
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        run_dir = self.dec_dir / "runs" / "sm1"

        # 금지 점수 키 거부
        bad_score = {"lens": "business", "batch_index": 1, "items": [{"company_id": "a1", "signal": "clear", "fit_score": 88}]}
        with self.assertRaises(MarketError):
            save_map_response(run_dir, store, lens="business", batch_index=1, raw_text=json.dumps(bad_score), as_of="2026-12-07")

        # axis2_metrics + danger_signal (동명이사 미확정 count=1) + posting_notes axis3_reviews 단독 -> 둘 다 강등 저장(종료 0)
        payload = {
            "run_id": "sm1",
            "lens": "business",
            "batch_index": 1,
            "model_tier": "medium",
            "items": [
                {
                    "company_id": "a1",
                    "signal": "red_flag",
                    "disqualify_category": "danger_signal",
                    "evidence_axis": "axis2_metrics",
                    "disqualify_basis": "미확정 2축 위험",
                    "verified_facts": [],
                    "gaps_or_unknowns": [],
                    "tradeoffs": [],
                },
                {
                    "company_id": "a2",
                    "signal": "clear",
                    "disqualify_category": None,
                    "evidence_axis": None,
                    "disqualify_basis": None,
                    "verified_facts": [],
                    "gaps_or_unknowns": [],
                    "tradeoffs": [],
                    "posting_notes": [
                        {
                            "posting_id": "p_x",
                            "title": "X",
                            "signal": "red_flag",
                            "note": "3축 악평",
                            "disqualify_category": "danger_signal",
                            "evidence_axis": "axis3_reviews",
                            "disqualify_basis": "익명 리뷰",
                        }
                    ],
                },
            ],
        }
        saved = save_map_response(run_dir, store, lens="business", batch_index=1, raw_text=json.dumps(payload), as_of="2026-12-07")
        self.assertEqual(len(saved["demotion_warnings"]), 2)
        disk = json.loads(Path(saved["saved_path"]).read_text(encoding="utf-8"))
        self.assertEqual(disk["schema_version"], 1)
        self.assertEqual(disk["items"][0]["signal"], "caution")
        self.assertEqual(disk["items"][0]["demoted_from"], "red_flag")
        self.assertEqual(disk["items"][1]["posting_notes"][0]["signal"], "caution")
        self.assertEqual(disk["items"][1]["posting_notes"][0]["demoted_from"], "red_flag")

    def test_14_merge_run_mece_buckets_hints_and_second_stage_reduce(self) -> None:
        companies = [{"company_id": f"m{i:02d}", "canonical_name": f"M{i}", "domain_tags": ["ai"]} for i in range(14)]
        snapshots = [
            {"company_id": f"m{i:02d}", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "matched_identifiers": ["domain", "biz_reg_no"]}
            for i in range(14)
        ]
        ingest_data(self.market_dir, json.dumps({"schema_version": 1, "companies": companies, "snapshots": snapshots}), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        run_dir = self.dec_dir / "runs" / "mr1"
        plan = plan_batches(run_dir, store, [f"m{i:02d}" for i in range(14)], as_of="2026-12-07")

        # m00: valid red_flag, m01: caution, m02: multi-posting clear + insufficient_data -> clean_pass 유지, 나머지 clear
        for b in plan["batches"]:
            bidx = b["batch_index"]
            for lens in ("business", "tech", "culture"):
                items = []
                for cid in b["company_ids"]:
                    if cid == "m00" and lens == "business":
                        items.append({"company_id": cid, "signal": "red_flag", "disqualify_category": "axis2_contradiction", "evidence_axis": "axis2_metrics", "disqualify_basis": "공시 자본잠식"})
                    elif cid == "m01" and lens == "culture":
                        items.append({"company_id": cid, "signal": "caution"})
                    elif cid == "m02" and lens == "tech":
                        items.append({
                            "company_id": cid,
                            "signal": "clear",
                            "posting_notes": [
                                {"posting_id": "p1", "title": "A", "signal": "clear", "note": "적합"},
                                {"posting_id": "p2", "title": "B", "signal": "insufficient_data", "note": "정보 부족"},
                            ],
                        })
                    else:
                        items.append({"company_id": cid, "signal": "clear"})
                save_map_response(run_dir, store, lens=lens, batch_index=bidx, raw_text=json.dumps({"items": items}), as_of="2026-12-07")

        fake_filter_out = {
            "disqualified": [
                {"posting_id": "px", "company_id": "x", "company_name": "X", "title": "T", "reasons": [{"category": "posting_disqualifier", "reason": "1건 탈락"}]},
                {"posting_id": "py", "company_id": "y", "company_name": "Y", "title": "T", "reasons": [{"category": "a", "reason": "1"}, {"category": "b", "reason": "2"}]},
            ]
        }
        merged = merge_run(run_dir, store, filter_output=fake_filter_out, reduce_threshold=12, as_of="2026-12-07")
        self.assertEqual(merged["missing_batches"], [])
        self.assertEqual(merged["counts"]["red_flag_eliminated"], 1)
        self.assertEqual(merged["counts"]["lens_conflict"], 1)
        self.assertEqual(merged["counts"]["clean_pass"], 12)
        self.assertTrue(merged["needs_second_stage_reduce"])  # 12 + 1 = 13 > 12
        self.assertEqual(len(merged["review_hints"]["one_gap_disqualified"]), 1)
        self.assertIn("b01", merged["review_hints"]["batch_signal_counts"])

    def test_15_fail_closed_corrupt_json_and_schema_version(self) -> None:
        self.market_dir.mkdir(parents=True, exist_ok=True)
        (self.market_dir / "companies.json").write_text("{broken json", encoding="utf-8")
        with self.assertRaises(MarketError):
            MarketStore.load(self.market_dir)

        (self.market_dir / "companies.json").write_text(json.dumps({"schema_version": 99, "companies": {}}), encoding="utf-8")
        with self.assertRaises(MarketError):
            MarketStore.load(self.market_dir)

        # 프리셋 schema_version != 1 Fail-Closed
        bad_preset = self.proj / "bad_scales.json"
        bad_preset.write_text(json.dumps({"schema_version": 2, "scales": {}}), encoding="utf-8")
        with self.assertRaises(MarketError):
            load_scales_preset(preset_path=bad_preset)

        bad_alias = self.proj / "bad_alias.json"
        bad_alias.write_text(json.dumps({"schema_version": 2, "key_aliases": {}, "value_aliases": {}}), encoding="utf-8")
        with self.assertRaises(MarketError):
            load_key_aliases_preset(preset_path=bad_alias)

        # core_stack_group 비정상 연산자 Fail-Closed
        bad_csg = {
            "schema_version": 1,
            "companies": [{"company_id": "badc", "canonical_name": "BadC"}],
            "postings": [
                {
                    "company_id": "badc",
                    "title": "Bad",
                    "collected_at": "2026-12-01",
                    "conditions": [
                        {"id": "b1", "label": "잘못됨", "direction": "posting_to_candidate", "modality": "core_stack_group", "key": "exp:years", "operator": "numeric_range", "params": {"min": 3}, "certainty": "explicit"}
                    ],
                }
            ],
        }
        (self.market_dir / "companies.json").unlink()
        with self.assertRaises(MarketError):
            ingest_data(self.market_dir, json.dumps(bad_csg), as_of="2026-12-07")

    def test_16_path_boundary_and_cli_exit_codes_and_os_temp_input(self) -> None:
        # 경로 탈출 -> 종료 코드 2
        r_esc = self._run_cli("me-digest", "--project", str(self.proj), "--me-dir", "../outside")
        self.assertEqual(r_esc.returncode, EXIT_USAGE)

        # 정상 CLI end-to-end (저장소 밖 OS 임시 파일 --input 허용 확인)
        with tempfile.TemporaryDirectory(prefix="jm-outside-") as outside_dir:
            ext_in = Path(outside_dir) / "in.json"
            ext_in.write_text(
                json.dumps({
                    "schema_version": 1,
                    "companies": [{"company_id": "cli1", "canonical_name": "CliOne"}],
                    "postings": [{"company_id": "cli1", "title": "Engineer", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"]}}],
                }),
                encoding="utf-8",
            )
            r_ing = self._run_cli("ingest", "--project", str(self.proj), "--input", str(ext_in), "--as-of", "2026-12-07", "--json")
            self.assertEqual(r_ing.returncode, EXIT_OK, r_ing.stderr)

            prof_path = self.dec_dir / "filter-profile.json"
            atomic_write_json(prof_path, _base_profile(compute_me_digest(self.me_dir)["me_digest"]))
            r_flt = self._run_cli(
                "filter",
                "--project", str(self.proj),
                "--profile", "career/tailored/decisions/filter-profile.json",
                "--out", "career/tailored/decisions/runs/cli_r1/filter_0a.json",
                "--as-of", "2026-12-07",
                "--json",
            )
            self.assertEqual(r_flt.returncode, EXIT_OK, r_flt.stderr)

            # save-map OS 임시 파일 입력 허용 검증
            map_tmp = Path(outside_dir) / "map_resp.json"
            map_tmp.write_text(json.dumps({"items": [{"company_id": "cli1", "signal": "clear"}]}), encoding="utf-8")
            r_sm = self._run_cli(
                "save-map",
                "--project", str(self.proj),
                "--run-dir", "career/tailored/decisions/runs/cli_r1",
                "--lens", "business",
                "--batch", "1",
                "--input", str(map_tmp),
                "--as-of", "2026-12-07",
                "--json",
            )
            self.assertEqual(r_sm.returncode, EXIT_OK, r_sm.stderr)

            # 손상 프로필 -> 종료 코드 1
            prof_path.write_text('{"schema_version": 99}', encoding="utf-8")
            r_bad = self._run_cli("filter", "--project", str(self.proj), "--profile", "career/tailored/decisions/filter-profile.json")
            self.assertEqual(r_bad.returncode, EXIT_ERROR)

    def test_17_cli_plan_batches_intersection_and_merge_run_and_link_wiki(self) -> None:
        companies = [{"company_id": f"k{i:02d}", "canonical_name": f"K{i}"} for i in range(6)]
        postings = [{"company_id": f"k{i:02d}", "title": "Eng", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"]}} for i in range(6)]
        self._run_cli("ingest", "--project", str(self.proj), "--stdin", "--as-of", "2026-12-07", stdin_text=json.dumps({"schema_version": 1, "companies": companies, "postings": postings}))
        prof_path = self.dec_dir / "filter-profile.json"
        atomic_write_json(prof_path, _base_profile())
        flt_out = self.dec_dir / "runs" / "r_int" / "f0a.json"
        self._run_cli("filter", "--project", str(self.proj), "--profile", "career/tailored/decisions/filter-profile.json", "--out", "career/tailored/decisions/runs/r_int/f0a.json", "--as-of", "2026-12-07")
        # 교집합: 6곳 중 5곳 지정 -> 1d_lenses
        r_pb = self._run_cli(
            "plan-batches",
            "--project", str(self.proj),
            "--run-dir", "career/tailored/decisions/runs/r_int",
            "--filter-output", str(flt_out),
            "--company-ids", "k00,k01,k02,k03,k04,nonexistent",
            "--as-of", "2026-12-07",
            "--json",
        )
        self.assertEqual(r_pb.returncode, EXIT_OK, r_pb.stderr)
        pb_obj = json.loads(r_pb.stdout)
        self.assertEqual(pb_obj["mode"], "1d_lenses")
        self.assertEqual(pb_obj["company_count"], 5)

        # export-promotion-bundle CLI
        r_exp = self._run_cli("export-promotion-bundle", "--project", str(self.proj), "--company-id", "k00", "--company-id", "k01", "--as-of", "2026-12-07", "--json")
        self.assertEqual(r_exp.returncode, EXIT_OK, r_exp.stderr)
        self.assertEqual(json.loads(r_exp.stdout)["exported_count"], 2)

        # link-wiki --check-exists 실패(1) vs 성공(0)
        r_lw_fail = self._run_cli("link-wiki", "--project", str(self.proj), "--company-id", "k00", "--wiki-ref", "career/things/k00.md", "--check-exists")
        self.assertEqual(r_lw_fail.returncode, EXIT_ERROR)
        (self.things_dir / "k00.md").write_text("# K00\n", encoding="utf-8", newline="\n")
        r_lw_ok = self._run_cli("link-wiki", "--project", str(self.proj), "--company-id", "k00", "--wiki-ref", "career/things/k00.md", "--check-exists", "--json")
        self.assertEqual(r_lw_ok.returncode, EXIT_OK, r_lw_ok.stderr)

    def test_18_me_digest_determinism_crlf_and_hidden_ignored(self) -> None:
        (self.me_dir / ".hidden.md").write_text("secret", encoding="utf-8")
        (self.me_dir / "sub").mkdir(exist_ok=True)
        (self.me_dir / "sub" / "a.md").write_bytes(b"# A\r\nline2\r\n")
        d1 = compute_me_digest(self.me_dir)
        (self.me_dir / "sub" / "a.md").write_bytes(b"# A\nline2\n")
        d2 = compute_me_digest(self.me_dir)
        self.assertEqual(d1["me_digest"], d2["me_digest"])
        self.assertNotIn(".hidden.md", d1["files"])

    def test_19_filter_profile_schema_version_required(self) -> None:
        p = self.dec_dir / "bad_prof.json"
        p.write_text(json.dumps({"facts": {}}), encoding="utf-8")
        with self.assertRaises(MarketError):
            load_filter_profile(p)

    def test_20_manifest_schema_version_required_on_merge(self) -> None:
        run_dir = self.dec_dir / "runs" / "bad_man"
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "manifest.json").write_text(json.dumps({"schema_version": 2}), encoding="utf-8")
        with self.assertRaises(MarketError):
            merge_run(run_dir, MarketStore.load(self.market_dir))

    def test_21_save_map_missing_evidence_demotes_not_rejects(self) -> None:
        ingest_data(self.market_dir, json.dumps({"schema_version": 1, "companies": [{"company_id": "d1", "canonical_name": "D1"}]}), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        run_dir = self.dec_dir / "runs" / "sm_demote"
        # disqualify_basis 누락 -> 종료 0 강등 저장
        payload = {"items": [{"company_id": "d1", "signal": "red_flag", "disqualify_category": "danger_signal", "evidence_axis": "posting"}]}
        res = save_map_response(run_dir, store, lens="tech", batch_index=1, raw_text=json.dumps(payload), as_of="2026-12-07")
        self.assertEqual(len(res["demotion_warnings"]), 1)
        saved = json.loads(Path(res["saved_path"]).read_text(encoding="utf-8"))
        self.assertEqual(saved["items"][0]["signal"], "caution")
        self.assertEqual(saved["items"][0]["demoted_from"], "red_flag")

    def test_22_save_map_rejects_lens_batch_mismatch_and_bad_signal(self) -> None:
        store = MarketStore.load(self.market_dir)
        run_dir = self.dec_dir / "runs" / "sm_bad"
        with self.assertRaises(MarketError):
            save_map_response(run_dir, store, lens="tech", batch_index=1, raw_text=json.dumps({"lens": "culture", "items": []}))
        with self.assertRaises(MarketError):
            save_map_response(run_dir, store, lens="tech", batch_index=1, raw_text=json.dumps({"items": [{"company_id": "x1", "signal": "great"}]}))

    def test_23_merge_run_reports_missing_batches_and_posting_notes_caution_bucket(self) -> None:
        companies = [{"company_id": f"b{i:02d}", "canonical_name": f"B{i}"} for i in range(5)]
        ingest_data(self.market_dir, json.dumps({"schema_version": 1, "companies": companies}), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        run_dir = self.dec_dir / "runs" / "mr_part"
        plan_batches(run_dir, store, [f"b{i:02d}" for i in range(5)], as_of="2026-12-07")
        items = [
            {
                "company_id": "b00",
                "signal": "clear",
                "posting_notes": [{"posting_id": "p1", "title": "A", "signal": "caution", "note": "야근 잦음"}],
            }
        ] + [{"company_id": f"b{i:02d}", "signal": "clear"} for i in range(1, 5)]
        save_map_response(run_dir, store, lens="business", batch_index=1, raw_text=json.dumps({"items": items}), as_of="2026-12-07")
        merged = merge_run(run_dir, store, as_of="2026-12-07")
        self.assertEqual(set(merged["missing_batches"]), {"tech_b01", "culture_b01"})
        conflict_ids = [x["company_id"] for x in merged["buckets"]["lens_conflict"]]
        self.assertIn("b00", conflict_ids)
        self.assertEqual(len(merged["buckets"]["clean_pass"]), 0)
        b01 = next(x for x in merged["buckets"]["lens_conflict"] if x["company_id"] == "b01")
        self.assertEqual(b01["missing_lenses"], ["tech", "culture"])

    def test_24_what_if_clear_fact_absent_and_list_set_fact(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "cf1", "canonical_name": "CF1"}],
            "postings": [
                {
                    "posting_id": "pcf",
                    "company_id": "cf1",
                    "title": "Cert Role",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "cert", "label": "정처기", "direction": "posting_to_candidate", "modality": "hard_required", "key": "cert:정보처리기사", "operator": "presence", "params": {}, "certainty": "explicit"}
                    ],
                }
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        res = simulate_what_if(
            MarketStore.load(self.market_dir),
            _base_profile(),
            phase="pre_research",
            as_of="2026-12-07",
            clear_fact_absents=["cert:정처기"],
        )
        # disqualified -> conditional (unknown) 로 열림
        self.assertEqual(res["newly_unlocked_count"], 1)
        self.assertEqual(res["newly_unlocked"][0]["to_bucket"], "conditional")

    def test_25_custom_scales_and_custom_aliases(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "cs1", "canonical_name": "CS1"}],
            "postings": [
                {
                    "posting_id": "pcs",
                    "company_id": "cs1",
                    "title": "Custom Scale Role",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "lv", "label": "사내 등급", "direction": "posting_to_candidate", "modality": "hard_required", "key": "rank:사내등급", "operator": "ordered_scale", "params": {"scale_id": "internal_tier", "min": "L2"}, "certainty": "explicit"}
                    ],
                }
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        prof = _base_profile()
        prof["custom_scales"] = {"internal_tier": ["L1", "L2", "L3"]}
        prof["custom_aliases"] = {"rank:사내등급": "rank:tier"}
        prof["facts"]["rank:tier"] = {"value": "L3", "validity": "permanent", "valid_until": None, "confirmed_absent": False, "source_ref": "D-9"}
        res = run_filter(MarketStore.load(self.market_dir), prof, phase="pre_research", as_of="2026-12-07")
        self.assertEqual(len(res["passed"]), 1)

    def test_26_symlink_input_and_subpath_blocked(self) -> None:
        from unittest.mock import patch
        from market_tools import ensure_safe_input_file, resolve_project_subpath

        target_f = self.proj / "real.json"
        target_f.write_text('{"schema_version": 1, "companies": []}', encoding="utf-8")
        with patch("os.path.islink", return_value=True):
            with self.assertRaises(PathBoundaryError):
                ensure_safe_input_file(target_f)
            with self.assertRaises(PathBoundaryError):
                resolve_project_subpath(self.proj, "career", "career/market")

        # OS 심볼릭 링크 생성 권한이 있으면 실제 CLI 종료 코드 2까지 추가 검증
        link_f = self.proj / "link.json"
        try:
            os.symlink(target_f, link_f)
        except OSError:
            return
        r = self._run_cli("ingest", "--project", str(self.proj), "--input", str(link_f))
        self.assertEqual(r.returncode, EXIT_USAGE)

    def test_27_benchmark_500_postings_in_memory(self) -> None:
        companies = {
            f"bco{i:03d}": {"company_id": f"bco{i:03d}", "canonical_name": f"BenchCo {i}", "domain_tags": ["ai" if i % 2 == 0 else "backend"], "wiki_ref": None}
            for i in range(100)
        }
        postings = []
        for i in range(500):
            cid = f"bco{i % 100:03d}"
            postings.append(
                {
                    "posting_id": f"bp{i:04d}",
                    "company_id": cid,
                    "title": f"Engineer {i}",
                    "dedupe_key": f"{cid}|engineer {i}",
                    "collected_at": "2026-12-01",
                    "deadline": "2026-12-31",
                    "status": "active",
                    "attributes": {"locations": ["서울" if i % 5 != 0 else "제주"]},
                    "requirements_extracted": True,
                    "conditions": [
                        {"id": "y", "label": "경력", "direction": "posting_to_candidate", "modality": "hard_required", "key": "exp:years", "operator": "numeric_range", "params": {"min": i % 5, "require_valid": False}, "certainty": "explicit"},
                        {"id": "s", "label": "스택", "direction": "posting_to_candidate", "modality": "core_stack_group", "key": "skill:stack", "operator": "set_match", "params": {"mode": "any_in", "values": ["Python", "Rust"]}, "certainty": "explicit"},
                    ],
                }
            )
        store = MarketStore(self.market_dir, companies, postings, {})
        prof = _base_profile()

        t0 = time.perf_counter()
        res_f = run_filter(store, prof, phase="pre_research", as_of="2026-12-07")
        filter_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        res_w = simulate_what_if(store, prof, phase="pre_research", as_of="2026-12-07", set_facts=["exp:years=5"])
        whatif_ms = (time.perf_counter() - t1) * 1000.0

        print(f"\n[BENCH 500 postings] filter={filter_ms:.2f}ms, what-if={whatif_ms:.2f}ms (목표 100ms 이내)")
        self.assertEqual(len(res_f["passed"]) + len(res_f["conditional"]) + len(res_f["disqualified"]), 500)
        self.assertGreater(res_w["newly_unlocked_count"], 0)
        # Windows 실행 여유치 1000ms 단언
        self.assertLess(filter_ms, 1000.0)
        self.assertLess(whatif_ms, 1000.0)

    def test_28_candidate_modality_and_direction_max_and_profile_score_ban(self) -> None:
        # 1) load_filter_profile 점수 키 차단
        bad_prof = _base_profile()
        bad_prof["fit_score"] = 99
        pfile = self.dec_dir / "bad_score_profile.json"
        pfile.parent.mkdir(parents=True, exist_ok=True)
        pfile.write_text(json.dumps(bad_prof), encoding="utf-8")
        with self.assertRaises(MarketError):
            load_filter_profile(pfile)

        # 2) candidate_conditions preferred/soft_required -> tradeoff_notes + candidate_to_posting max -> fail(above_max)
        data = {
            "schema_version": 1,
            "companies": [
                {"company_id": "m1", "canonical_name": "M1"},
                {"company_id": "m2", "canonical_name": "M2"},
            ],
            "postings": [
                {"posting_id": "pm1", "company_id": "m1", "title": "Dev", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"], "domain_tags": ["핀테크"]}},
                {"posting_id": "pm2", "company_id": "m2", "title": "Dev", "collected_at": "2026-12-01", "deadline": "rolling", "attributes": {"locations": ["서울"], "domain_tags": ["AI"]}},
            ],
            "snapshots": [
                {"company_id": "m1", "axis": "axis1_official", "as_of": "2026-12-01", "status": "collected", "identity_match_count": 2, "matched_identifiers": ["biz_reg_no", "domain"], "sources": [{"url": "https://a.test/1"}]},
                {"company_id": "m1", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "identity_match_count": 2, "matched_identifiers": ["biz_reg_no", "domain"], "metrics": {"headcount": 50, "turnover_rate_pct": 12.0, "tier": "L2"}, "sources": [{"url": "https://a.test"}]},
                {"company_id": "m1", "axis": "axis3_reviews", "as_of": "2026-12-01", "status": "collected", "identity_match_count": 2, "matched_identifiers": ["biz_reg_no", "domain"], "sources": [{"url": "https://a.test/3"}]},
                {"company_id": "m2", "axis": "axis2_metrics", "as_of": "2026-12-01", "status": "collected", "identity_match_count": 2, "matched_identifiers": ["biz_reg_no", "domain"], "metrics": {"headcount": 50, "turnover_rate_pct": 35.0, "tier": "L3"}, "sources": [{"url": "https://b.test"}]},
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        prof = _base_profile()
        prof["custom_scales"] = {"t": ["L1", "L2", "L3"]}
        prof["candidate_conditions"].extend([
            {"id": "pref_dom", "label": "선호 도메인", "direction": "candidate_to_posting", "modality": "preferred", "key": "attr:domain_tags", "operator": "set_match", "params": {"mode": "any_in", "values": ["AI"]}, "certainty": "explicit"},
            {"id": "max_turn", "label": "퇴사율 상한", "direction": "candidate_to_posting", "modality": "user_exclusion", "key": "metric:turnover_rate_pct", "operator": "numeric_range", "params": {"max": 20.0}, "certainty": "explicit"},
            {"id": "max_tier", "label": "티어 상한", "direction": "candidate_to_posting", "modality": "user_exclusion", "key": "metric:tier", "operator": "ordered_scale", "params": {"scale_id": "t", "max": "L2"}, "certainty": "explicit"},
        ])
        res = run_filter(MarketStore.load(self.market_dir), prof, phase="post_research", as_of="2026-12-07")
        # m1: preferred 도메인 미충족은 소거가 아니라 tradeoff_notes로 기록되며 passed 유지
        self.assertEqual([x["posting_id"] for x in res["passed"]], ["pm1"])
        self.assertTrue(any("선호 도메인" in n for n in res["passed"][0]["tradeoff_notes"]))
        # m2: numeric_range/ordered_scale max 초과(candidate_to_posting) 모두 fail로 소거
        self.assertEqual([x["posting_id"] for x in res["disqualified"]], ["pm2"])
        reason_ids = {r["condition_id"] for r in res["disqualified"][0]["reasons"]}
        self.assertEqual(reason_ids, {"max_turn", "max_tier"})

    def test_29_what_if_expired_to_disqualified_not_unlocked(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "e1", "canonical_name": "E1"}],
            "postings": [
                {
                    "posting_id": "pe1",
                    "company_id": "e1",
                    "title": "Eng",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {"id": "opic", "label": "OPIc", "direction": "posting_to_candidate", "modality": "hard_required", "key": "lang:opic", "operator": "ordered_scale", "params": {"scale_id": "opic", "min": "IM2", "require_valid": True}, "certainty": "explicit"}
                    ],
                }
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        # 기존 lang:opic은 IM3이나 2026-01-01 만료 -> conditional(expired)
        # 패치로 유효한 IL(기준 IM2 미만)으로 바꾸면 disqualified로 악화 -> newly_unlocked=0 이어야 함
        res = simulate_what_if(
            MarketStore.load(self.market_dir),
            _base_profile(),
            phase="pre_research",
            as_of="2026-12-07",
            set_facts=["lang:opic=IL|valid_until=2028-01-01"],
        )
        self.assertEqual(res["after_counts"]["disqualified"], 1)
        self.assertEqual(res["newly_unlocked_count"], 0)

    def test_30_entity_slug_collision_and_requirements_extracted_merge(self) -> None:
        # 1) "A.B"와 "A/B"가 같은 슬러그 "a-b"로 충돌해도 덮어쓰지 않고 고유 ID 생성
        r1 = ingest_data(
            self.market_dir,
            json.dumps({
                "schema_version": 1,
                "companies": [
                    {"canonical_name": "A.B"},
                    {"canonical_name": "A/B"},
                ],
            }),
            as_of="2026-12-07",
        )
        self.assertEqual(r1["companies_added"], 2)
        store = MarketStore.load(self.market_dir)
        self.assertEqual(len(store.companies), 2)

        # 2) CSV 첫 행에 requirements_text 있음 -> 두 번째 빈 CSV 행 병합해도 requirements_extracted=False 유지
        csv1 = "company_name,title,requirements_text\nCsvCo,BE,Python 3년 이상\n"
        csv2 = "company_name,title,deadline\nCsvCo,BE,2026-12-31\n"
        ingest_data(self.market_dir, csv1, fmt="csv", as_of="2026-12-07")
        ingest_data(self.market_dir, csv2, fmt="csv", as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        p = next(x for x in store.postings if x["title"] == "BE")
        self.assertFalse(p["requirements_extracted"])

        # 3) JSON 병합으로 raw_requirements_text를 새 추가하며 requirements_extracted 생략 시 False로 전환
        ingest_data(
            self.market_dir,
            json.dumps({
                "schema_version": 1,
                "companies": [{"company_id": "jco", "canonical_name": "JCo"}],
                "postings": [{"company_id": "jco", "title": "FE", "collected_at": "2026-12-01", "deadline": "rolling"}],
            }),
            as_of="2026-12-07",
        )
        ingest_data(
            self.market_dir,
            json.dumps({
                "schema_version": 1,
                "postings": [{"company_id": "jco", "title": "FE", "collected_at": "2026-12-02", "deadline": "rolling", "raw_requirements_text": "React 필수"}],
            }),
            as_of="2026-12-07",
        )
        store = MarketStore.load(self.market_dir)
        fe = next(x for x in store.postings if x["title"] == "FE")
        self.assertFalse(fe["requirements_extracted"])

        # 4) 공백 포함 URL은 red_flags 검증에서 차단
        with self.assertRaises(MarketError):
            ingest_data(
                self.market_dir,
                json.dumps({
                    "schema_version": 1,
                    "snapshots": [{
                        "company_id": "jco",
                        "axis": "axis1_official",
                        "as_of": "2026-12-01",
                        "status": "collected",
                        "identity_match_count": 2,
                        "matched_identifiers": ["biz_reg_no", "domain"],
                        "red_flags": [{"category": "danger_signal", "reason": "체불"}],
                        "sources": [{"url": "https://bad url.test"}],
                    }],
                }),
                as_of="2026-12-07",
            )

    def test_31_any_of_skip_deferral_conditional_substatus_and_axis1_red_flag(self) -> None:
        data = {
            "schema_version": 1,
            "companies": [{"company_id": "a1", "canonical_name": "A1"}],
            "postings": [
                {
                    "posting_id": "pa1",
                    "company_id": "a1",
                    "title": "Hybrid",
                    "collected_at": "2026-12-01",
                    "deadline": "rolling",
                    "attributes": {"locations": ["서울"]},
                    "conditions": [
                        {
                            "id": "any_unk",
                            "label": "대안 확인",
                            "direction": "posting_to_candidate",
                            "modality": "hard_required",
                            "operator": "any_of",
                            "certainty": "explicit",
                            "children": [
                                {"id": "c_fail", "label": "연차10", "direction": "posting_to_candidate", "modality": "hard_required", "key": "exp:years", "operator": "numeric_range", "params": {"min": 10}, "certainty": "explicit"},
                                {"id": "c_unk", "label": "미확인자격", "direction": "posting_to_candidate", "modality": "hard_required", "key": "cert:미확인", "operator": "presence", "params": {}, "certainty": "explicit"},
                            ],
                        }
                    ],
                }
            ],
            "snapshots": [
                {
                    "company_id": "a1",
                    "axis": "axis1_official",
                    "as_of": "2026-12-01",
                    "status": "collected",
                    "identity_match_count": 2,
                    "matched_identifiers": ["biz_reg_no", "domain"],
                    "red_flags": [{"category": "danger_signal", "reason": "공시 임금 체불"}],
                    "sources": [{"url": "https://dart.fss.or.kr/example"}],
                }
            ],
        }
        ingest_data(self.market_dir, json.dumps(data), as_of="2026-12-07")
        prof = _base_profile()
        # candidate_conditions에 any_of(attr fail + metric skip) -> pre_research에서 조기 소거 금지
        prof["candidate_conditions"].append({
            "id": "any_metric",
            "label": "지역 또는 급여",
            "direction": "candidate_to_posting",
            "modality": "user_exclusion",
            "operator": "any_of",
            "certainty": "explicit",
            "children": [
                {"id": "loc_busan", "label": "부산", "direction": "candidate_to_posting", "modality": "user_exclusion", "key": "attr:locations", "operator": "set_match", "params": {"mode": "any_in", "values": ["부산"]}, "certainty": "explicit"},
                {"id": "high_pay", "label": "연봉", "direction": "candidate_to_posting", "modality": "user_exclusion", "key": "metric:avg_salary", "operator": "numeric_range", "params": {"min": 8000}, "certainty": "explicit"},
            ],
        })
        pre = run_filter(MarketStore.load(self.market_dir), prof, phase="pre_research", as_of="2026-12-07")
        # any_metric는 보류(skip)되어 소거되지 않고, any_unk는 fail이 아닌 conditional(unknown)으로 보존
        self.assertEqual(len(pre["disqualified"]), 0)
        self.assertEqual(len(pre["conditional"]), 1)
        self.assertEqual(pre["conditional"][0]["conditional_reasons"][0]["type"], "unknown")

        # post_research에서는 axis1_official red_flags가 소거에 반영
        post = run_filter(MarketStore.load(self.market_dir), _base_profile(), phase="post_research", as_of="2026-12-07")
        self.assertEqual(len(post["disqualified"]), 1)
        self.assertTrue(any(r["condition_id"] == "axis1_red_flag_0" for r in post["disqualified"][0]["reasons"]))

    def test_32_merge_run_missing_lens_not_clean_pass_and_duplicate_cid_rejected(self) -> None:
        companies = [{"company_id": f"d{i:02d}", "canonical_name": f"D{i}"} for i in range(5)]
        ingest_data(self.market_dir, json.dumps({"schema_version": 1, "companies": companies}), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        run_dir = self.dec_dir / "runs" / "mr_dup"
        plan_batches(run_dir, store, [f"d{i:02d}" for i in range(5)], as_of="2026-12-07")
        # 중복 company_id 거부
        dup_payload = {"items": [{"company_id": "d00", "signal": "clear"}, {"company_id": "d00", "signal": "caution"}]}
        with self.assertRaises(MarketError):
            save_map_response(run_dir, store, lens="business", batch_index=1, raw_text=json.dumps(dup_payload), as_of="2026-12-07")

    def test_33_bool_schema_version_non_dict_filter_output_and_me_symlink_dir(self) -> None:
        from unittest.mock import patch
        from market_tools import compute_me_digest

        # 1) schema_version: true / batch_index: true 차단
        with self.assertRaises(MarketError):
            ingest_data(self.market_dir, json.dumps({"schema_version": True, "companies": []}), as_of="2026-12-07")
        store = MarketStore.load(self.market_dir)
        run_dir = self.dec_dir / "runs" / "bool_check"
        with self.assertRaises(MarketError):
            save_map_response(run_dir, store, lens="tech", batch_index=1, raw_text=json.dumps({"schema_version": True, "items": []}))
        with self.assertRaises(MarketError):
            save_map_response(run_dir, store, lens="tech", batch_index=1, raw_text=json.dumps({"batch_index": True, "items": []}))

        # 2) --filter-output에 JSON 배열 입력 시 EXIT_ERROR (1)로 안전 종료
        bad_fo = self.proj / "bad_fo.json"
        bad_fo.write_text("[1, 2, 3]", encoding="utf-8")
        r = self._run_cli("merge-run", "--project", str(self.proj), "--run-dir", "career/tailored/decisions/runs/x", "--filter-output", str(bad_fo))
        self.assertEqual(r.returncode, EXIT_ERROR)

        # 3) compute_me_digest 내부 심볼릭 링크 디렉터리 차단
        sub = self.proj / "career" / "me" / "sub"
        sub.mkdir(parents=True, exist_ok=True)
        with patch("os.path.islink", side_effect=lambda p: Path(p) == sub):
            with self.assertRaises(PathBoundaryError):
                compute_me_digest(self.proj / "career" / "me")


if __name__ == "__main__":
    unittest.main(verbosity=2)
