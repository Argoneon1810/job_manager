"""5축 직교 추상 0토큰 2패스 필터(0a/0b) 및 범용 What-if 시뮬레이션 엔진."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
from typing import Any

from .contracts import (
    SCHEMA_VERSION,
    VALID_AXES,
    MarketError,
    PathBoundaryError,
    check_forbidden_score_keys,
    compute_me_digest,
    load_json_checked,
    load_key_aliases_preset,
    load_scales_preset,
    normalize_fact_key,
    normalize_match_value,
    parse_iso_date,
    today_iso,
    validate_condition_node,
)
from .entity_store import MarketStore, select_latest_snapshots


def load_filter_profile(profile_path: Path) -> dict[str, Any]:
    obj = load_json_checked(profile_path, expected_version=SCHEMA_VERSION, label="filter-profile.json")
    forbidden = check_forbidden_score_keys(obj)
    if forbidden:
        raise MarketError(f"filter-profile.json에 금지된 점수·서열 키가 포함되어 있습니다: {', '.join(forbidden)}")
    facts = obj.get("facts")
    if not isinstance(facts, dict):
        raise MarketError("filter-profile.json에 'facts' 객체가 필요합니다.")
    cand_conds = obj.get("candidate_conditions", [])
    if not isinstance(cand_conds, list):
        raise MarketError("filter-profile.json의 'candidate_conditions'는 리스트여야 합니다.")
    for idx, cond in enumerate(cand_conds):
        validate_condition_node(cond, f"filter-profile.candidate_conditions[{idx}]")
    return obj


def load_in_scope_company_ids(
    *,
    company_ids_arg: str | None = None,
    in_scope_file: Path | None = None,
) -> set[str] | None:
    """--company-ids(쉼표 구분) 및 --in-scope-file(JSON 배열·filter 출력·줄바꿈 평문)을 파싱한다."""
    result: set[str] | None = None

    if in_scope_file is not None:
        raw = in_scope_file.read_text(encoding="utf-8").strip()
        ids_from_file: set[str] = set()
        if raw:
            if raw[0] in "[{":
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise MarketError(f"in-scope 파일 JSON 구문 오류: {exc}") from exc
                if isinstance(parsed, list):
                    ids_from_file = {str(x).strip() for x in parsed if str(x).strip()}
                elif isinstance(parsed, dict):
                    arr = parsed.get("surviving_company_ids")
                    if arr is None:
                        arr = parsed.get("company_ids")
                    if not isinstance(arr, list):
                        raise MarketError(
                            "in-scope JSON 객체에는 'surviving_company_ids' 또는 'company_ids' 리스트가 필요합니다."
                        )
                    ids_from_file = {str(x).strip() for x in arr if str(x).strip()}
                else:
                    raise MarketError("in-scope JSON은 배열 또는 객체여야 합니다.")
            else:
                ids_from_file = {ln.strip() for ln in raw.splitlines() if ln.strip()}
        result = ids_from_file

    if company_ids_arg is not None:
        ids_from_arg = {x.strip() for x in company_ids_arg.split(",") if x.strip()}
        result = ids_from_arg if result is None else (result & ids_from_arg)

    return result


def _is_location_match(target_tok: str, cand_raw_items: list[str], value_aliases: dict[str, str]) -> bool:
    norm_t = normalize_match_value(target_tok, value_aliases)
    for raw_c in cand_raw_items:
        norm_c = normalize_match_value(raw_c, value_aliases)
        if not norm_c or not norm_t:
            continue
        if norm_c == norm_t or norm_c.startswith(norm_t) or norm_t.startswith(norm_c):
            return True
    return False


def _eval_set_match(
    actual_val: Any,
    params: dict[str, Any],
    *,
    is_location: bool,
    value_aliases: dict[str, str],
) -> tuple[str, str]:
    mode = params["mode"]
    req_vals = [str(x) for x in params.get("values", [])]
    if isinstance(actual_val, list):
        cand_list = [str(x) for x in actual_val]
    else:
        cand_list = [str(actual_val)]

    if is_location:
        matched = [rv for rv in req_vals if _is_location_match(rv, cand_list, value_aliases)]
    else:
        norm_cand = {normalize_match_value(c, value_aliases) for c in cand_list}
        matched = [rv for rv in req_vals if normalize_match_value(rv, value_aliases) in norm_cand]

    if mode == "any_in":
        ok = len(matched) >= 1
    elif mode == "all_in":
        ok = len(matched) == len(req_vals)
    elif mode == "none_in":
        ok = len(matched) == 0
    else:
        raise MarketError(f"허용되지 않은 set_match mode입니다: {mode!r}")

    detail = f"기준({mode}: {', '.join(req_vals)}) vs 내 기록({', '.join(cand_list) or '없음'})"
    return ("pass" if ok else "fail"), detail


def _eval_leaf(
    node: dict[str, Any],
    *,
    phase: str,
    as_of: str,
    norm_facts: dict[str, dict[str, Any]],
    posting: dict[str, Any],
    company: dict[str, Any],
    latest_axis2: dict[str, Any] | None,
    scales: dict[str, list[str]],
    key_aliases: dict[str, str],
    value_aliases: dict[str, str],
    unmatched_keys: set[str],
) -> dict[str, Any]:
    nid = str(node.get("id") or node.get("key") or "cond")
    label = str(node.get("label") or node.get("key") or nid)
    direction = node["direction"]
    operator = node["operator"]
    params = node.get("params") or {}
    certainty = node.get("certainty", "explicit")
    norm_key = normalize_fact_key(node["key"], key_aliases)

    if certainty == "ambiguous":
        return {"status": "conditional", "substatus": "ambiguous", "id": nid, "label": label, "detail": f"{label}: 공고 요건이 모호해 확인 필요"}

    # 값 조회
    if direction == "posting_to_candidate":
        fact = norm_facts.get(norm_key)
        if fact is None:
            unmatched_keys.add(norm_key)
            return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 프로필에 키({norm_key}) 미등록"}
        val = fact.get("value")
        confirmed_absent = bool(fact.get("confirmed_absent", False))
        validity = fact.get("validity", "permanent")
        valid_until = fact.get("valid_until")

        if val is None:
            if confirmed_absent:
                if operator == "set_match" and params.get("mode") == "none_in":
                    return {"status": "pass", "substatus": "ok", "id": nid, "label": label, "detail": f"{label}: 미보유 확인"}
                return {"status": "fail", "substatus": "confirmed_absent", "id": nid, "label": label, "detail": f"공고 기준({label}) vs 내 기록(미보유 확정)"}
            return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 내 기록 미확인(unknown)"}

        if validity == "expiring" and params.get("require_valid", False):
            if not valid_until:
                return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 유효기간 미입력"}
            if parse_iso_date(str(valid_until), "valid_until") < parse_iso_date(as_of, "as_of"):
                return {
                    "status": "conditional",
                    "substatus": "expired",
                    "id": nid,
                    "label": label,
                    "detail": f"공고 기준({label} 유효 필요) vs 내 기록({val}, 유효기간 {valid_until} 만료)",
                }
        actual_val = val
    else:
        # candidate_to_posting
        if norm_key.startswith("attr:"):
            attr_name = norm_key[5:]
            attrs = posting.get("attributes") or {}
            if attr_name == "company_id":
                actual_val = posting.get("company_id")
            elif attr_name == "domain_tags":
                actual_val = attrs.get("domain_tags") or company.get("domain_tags")
            else:
                actual_val = attrs.get(attr_name)
            if actual_val is None or actual_val == []:
                return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 공고 속성({norm_key}) 미명시"}
        elif norm_key.startswith("metric:"):
            if phase == "pre_research":
                return {"status": "skip", "substatus": "pre_research", "id": nid, "label": label, "detail": "0a단계 미적용"}
            metric_name = norm_key[7:]
            if (
                latest_axis2 is None
                or latest_axis2.get("status") != "collected"
                or int(latest_axis2.get("identity_match_count", 0)) < 2
            ):
                return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 2축 지표 미확정(식별자 일치 2 미만 또는 미수집)"}
            metrics = latest_axis2.get("metrics") or {}
            actual_val = metrics.get(metric_name)
            if actual_val is None:
                return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 2축 지표({metric_name}) 미공개"}
        else:
            return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 미지원 후보 조건 키({norm_key})"}

    # 연산자 평가
    if operator == "presence":
        ok = bool(actual_val)
        return {
            "status": "pass" if ok else "fail",
            "substatus": "ok" if ok else "absent",
            "id": nid,
            "label": label,
            "detail": f"공고 기준({label} 필요) vs 내 기록({'보유' if ok else '미보유'})",
        }

    if operator == "numeric_range":
        try:
            num = float(actual_val)
        except (TypeError, ValueError):
            return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 수치 해석 불가({actual_val!r})"}
        min_v = params.get("min")
        max_v = params.get("max")
        if min_v is not None and num < float(min_v):
            detail = (
                f"내 기준({label} 최소 {min_v}) vs 공고·기업 값({num:g})"
                if direction == "candidate_to_posting"
                else f"공고 기준({label} 최소 {min_v}) vs 내 기록({num:g})"
            )
            return {
                "status": "fail",
                "substatus": "below_min",
                "id": nid,
                "label": label,
                "detail": detail,
            }
        if max_v is not None and num > float(max_v):
            if direction == "candidate_to_posting":
                return {
                    "status": "fail",
                    "substatus": "above_max",
                    "id": nid,
                    "label": label,
                    "detail": f"내 기준({label} 상한 {max_v}) vs 공고·기업 값({num:g})",
                }
            return {
                "status": "conditional",
                "substatus": "overqualified_check",
                "id": nid,
                "label": label,
                "detail": f"공고 기준({label} 상한 {max_v}) vs 내 기록({num:g}, 상한 초과 확인 필요)",
            }
        return {"status": "pass", "substatus": "ok", "id": nid, "label": label, "detail": f"{label}: 통과({num:g})"}

    if operator == "ordered_scale":
        scale_id = params["scale_id"]
        if scale_id not in scales:
            raise MarketError(f"알 수 없는 ordered_scale 서열표입니다: {scale_id!r}")
        levels = scales[scale_id]
        idx_map = {lv.lower(): i for i, lv in enumerate(levels)}
        act_key = str(actual_val).strip().lower()
        if act_key not in idx_map:
            return {"status": "conditional", "substatus": "unknown", "id": nid, "label": label, "detail": f"{label}: 서열표({scale_id}) 밖 값({actual_val!r})"}
        act_i = idx_map[act_key]
        min_s = params.get("min")
        max_s = params.get("max")
        if min_s is not None:
            mk = str(min_s).strip().lower()
            if mk not in idx_map:
                raise MarketError(f"서열표({scale_id})에 없는 min 값입니다: {min_s!r}")
            if act_i < idx_map[mk]:
                detail = (
                    f"내 기준({label} {min_s} 이상) vs 공고·기업 값({actual_val})"
                    if direction == "candidate_to_posting"
                    else f"공고 기준({label} {min_s} 이상) vs 내 기록({actual_val})"
                )
                return {
                    "status": "fail",
                    "substatus": "below_min",
                    "id": nid,
                    "label": label,
                    "detail": detail,
                }
        if max_s is not None:
            xk = str(max_s).strip().lower()
            if xk not in idx_map:
                raise MarketError(f"서열표({scale_id})에 없는 max 값입니다: {max_s!r}")
            if act_i > idx_map[xk]:
                if direction == "candidate_to_posting":
                    return {
                        "status": "fail",
                        "substatus": "above_max",
                        "id": nid,
                        "label": label,
                        "detail": f"내 기준({label} {max_s} 이하) vs 공고·기업 값({actual_val})",
                    }
                return {
                    "status": "conditional",
                    "substatus": "overqualified_check",
                    "id": nid,
                    "label": label,
                    "detail": f"공고 기준({label} {max_s} 이하) vs 내 기록({actual_val}, 상한 초과 확인 필요)",
                }
        return {"status": "pass", "substatus": "ok", "id": nid, "label": label, "detail": f"{label}: 통과({actual_val})"}

    if operator == "set_match":
        st, detail = _eval_set_match(
            actual_val,
            params,
            is_location=(norm_key == "attr:locations"),
            value_aliases=value_aliases,
        )
        return {"status": st, "substatus": "ok" if st == "pass" else "mismatch", "id": nid, "label": label, "detail": f"{label}: {detail}"}

    raise MarketError(f"지원되지 않는 연산자입니다: {operator!r}")


def evaluate_condition(
    node: dict[str, Any],
    *,
    phase: str,
    as_of: str,
    norm_facts: dict[str, dict[str, Any]],
    posting: dict[str, Any],
    company: dict[str, Any],
    latest_axis2: dict[str, Any] | None,
    scales: dict[str, list[str]],
    key_aliases: dict[str, str],
    value_aliases: dict[str, str],
    unmatched_keys: set[str],
) -> dict[str, Any]:
    op = node["operator"]
    nid = str(node.get("id") or "cond")
    label = str(node.get("label") or nid)
    if node.get("certainty", "explicit") == "ambiguous":
        return {"status": "conditional", "substatus": "ambiguous", "id": nid, "label": label, "detail": f"{label}: 모호한 조건", "child_substatuses": ["ambiguous"]}

    if op in ("any_of", "all_of"):
        results = [
            evaluate_condition(
                child,
                phase=phase,
                as_of=as_of,
                norm_facts=norm_facts,
                posting=posting,
                company=company,
                latest_axis2=latest_axis2,
                scales=scales,
                key_aliases=key_aliases,
                value_aliases=value_aliases,
                unmatched_keys=unmatched_keys,
            )
            for child in node["children"]
        ]
        active = [r for r in results if r["status"] != "skip"]
        has_skip = len(active) < len(results)
        if not active:
            return {"status": "skip", "substatus": "pre_research", "id": nid, "label": label, "detail": "0a단계 미적용", "child_substatuses": []}

        statuses = [r["status"] for r in active]
        substatuses = [r.get("substatus", "") for r in active]
        if op == "any_of":
            if "pass" in statuses:
                st = "pass"
            elif all(s == "fail" for s in statuses):
                if has_skip:
                    return {
                        "status": "skip",
                        "substatus": "pre_research",
                        "id": nid,
                        "label": label,
                        "detail": f"{label}: 0b단계 미평가 대안 조건 존재로 보류",
                        "child_substatuses": ["pre_research"],
                    }
                st = "fail"
            else:
                st = "conditional"
        else:
            if "fail" in statuses:
                st = "fail"
            elif all(s == "pass" for s in statuses):
                st = "pass"
            else:
                st = "conditional"

        details = "; ".join(r["detail"] for r in active if r["status"] != "pass") or f"{label}: 통과"
        if st == "conditional":
            cond_subs = [r.get("substatus", "") for r in active if r["status"] == "conditional"]
            sub = "expired" if "expired" in cond_subs else (
                next((s for s in cond_subs if s not in ("ok", "skip", "")), "unknown")
            )
        elif st == "fail":
            fail_subs = [r.get("substatus", "") for r in active if r["status"] == "fail"]
            sub = next((s for s in fail_subs if s not in ("ok", "skip", "")), "mismatch")
        else:
            sub = "ok"
        return {"status": st, "substatus": sub, "id": nid, "label": label, "detail": details, "child_substatuses": substatuses}

    res = _eval_leaf(
        node,
        phase=phase,
        as_of=as_of,
        norm_facts=norm_facts,
        posting=posting,
        company=company,
        latest_axis2=latest_axis2,
        scales=scales,
        key_aliases=key_aliases,
        value_aliases=value_aliases,
        unmatched_keys=unmatched_keys,
    )
    res["child_substatuses"] = [res.get("substatus", "")]
    return res


def run_filter(
    store: MarketStore,
    profile: dict[str, Any],
    *,
    phase: str = "pre_research",
    as_of: str | None = None,
    me_dir: Path | None = None,
    in_scope_company_ids: set[str] | None = None,
    snapshot_max_age_days: int = 90,
    pre_research_threshold: int = 20,
    scales_preset_path: Path | None = None,
    aliases_preset_path: Path | None = None,
) -> dict[str, Any]:
    if phase not in ("pre_research", "post_research"):
        raise MarketError(f"허용되지 않은 phase입니다: {phase!r}")
    if snapshot_max_age_days < 0:
        raise PathBoundaryError("--snapshot-max-age-days는 0 이상의 정수여야 합니다.")

    as_of_str = as_of or today_iso()
    as_of_d = parse_iso_date(as_of_str, "as_of")

    scales = load_scales_preset(profile.get("custom_scales"), preset_path=scales_preset_path)
    key_aliases, value_aliases = load_key_aliases_preset(
        profile.get("custom_aliases"),
        profile.get("custom_value_aliases"),
        preset_path=aliases_preset_path,
    )

    norm_facts: dict[str, dict[str, Any]] = {}
    for raw_k, fval in (profile.get("facts") or {}).items():
        if not isinstance(fval, dict):
            raise MarketError(f"profile.facts[{raw_k!r}]는 객체여야 합니다.")
        norm_facts[normalize_fact_key(raw_k, key_aliases)] = fval

    stale_profile_warning: str | None = None
    actual_me_digest: str | None = None
    if me_dir is not None and me_dir.exists():
        digest_info = compute_me_digest(me_dir)
        actual_me_digest = digest_info["me_digest"]
        prof_digest = profile.get("me_digest")
        if prof_digest and prof_digest != actual_me_digest:
            stale_profile_warning = (
                f"career/me/ 내용이 변경되어 filter-profile.json(me_digest={prof_digest[:12]}...)이 오래되었습니다(현재 {actual_me_digest[:12]}...). 재반영을 권장합니다."
            )

    passed: list[dict[str, Any]] = []
    conditional: list[dict[str, Any]] = []
    disqualified: list[dict[str, Any]] = []
    archived: list[dict[str, Any]] = []
    unmatched_keys: set[str] = set()
    needs_extraction: list[str] = []
    stale_snapshots: list[dict[str, Any]] = []
    stale_seen: set[tuple[str, str]] = set()
    company_wiki_refs: dict[str, dict[str, Any]] = {}

    cand_conds = list(profile.get("candidate_conditions") or [])

    for posting in store.postings:
        cid = posting["company_id"]
        if in_scope_company_ids is not None and cid not in in_scope_company_ids:
            continue
        comp = store.companies.get(cid, {"company_id": cid, "canonical_name": cid, "domain_tags": [], "wiki_ref": None})
        wiki_ref = comp.get("wiki_ref")
        company_wiki_refs[cid] = {"wiki_ref": wiki_ref, "has_wiki_ref": bool(wiki_ref)}

        dl = posting.get("deadline", "unknown")
        expired_dl = dl not in ("unknown", "rolling") and parse_iso_date(dl, "deadline") < as_of_d
        if posting.get("status") == "archived" or expired_dl:
            archived.append(
                {
                    "posting_id": posting["posting_id"],
                    "company_id": cid,
                    "company_name": comp["canonical_name"],
                    "title": posting["title"],
                    "deadline": dl,
                }
            )
            continue

        latest_snaps = select_latest_snapshots(store.snapshots, cid, as_of_str)
        latest_axis2 = latest_snaps.get("axis2_metrics")

        disq_reasons: list[dict[str, Any]] = []
        cond_reasons: list[dict[str, Any]] = []
        tradeoff_notes: list[str] = []

        for cnode in posting.get("conditions") or []:
            res = evaluate_condition(
                cnode,
                phase=phase,
                as_of=as_of_str,
                norm_facts=norm_facts,
                posting=posting,
                company=comp,
                latest_axis2=latest_axis2,
                scales=scales,
                key_aliases=key_aliases,
                value_aliases=value_aliases,
                unmatched_keys=unmatched_keys,
            )
            mod = cnode["modality"]
            if res["status"] == "fail":
                if mod == "hard_required":
                    disq_reasons.append(
                        {
                            "category": "posting_disqualifier",
                            "condition_id": res["id"],
                            "reason": res["detail"],
                            "source": posting.get("source_ref") or posting.get("source_url") or posting["posting_id"],
                        }
                    )
                elif mod == "core_stack_group":
                    disq_reasons.append(
                        {
                            "category": "core_stack_zero_match",
                            "condition_id": res["id"],
                            "reason": res["detail"],
                            "source": posting.get("source_ref") or posting.get("source_url") or posting["posting_id"],
                        }
                    )
                else:
                    tradeoff_notes.append(f"[{mod}] {res['detail']}")
            elif res["status"] == "conditional":
                if mod in ("hard_required", "core_stack_group"):
                    cond_reasons.append(
                        {
                            "type": res["substatus"],
                            "condition_id": res["id"],
                            "detail": res["detail"],
                        }
                    )

        for cnode in cand_conds:
            res = evaluate_condition(
                cnode,
                phase=phase,
                as_of=as_of_str,
                norm_facts=norm_facts,
                posting=posting,
                company=comp,
                latest_axis2=latest_axis2,
                scales=scales,
                key_aliases=key_aliases,
                value_aliases=value_aliases,
                unmatched_keys=unmatched_keys,
            )
            if res["status"] == "skip":
                continue
            mod = cnode["modality"]
            if res["status"] == "fail":
                if mod in ("hard_required", "user_exclusion", "core_stack_group"):
                    disq_reasons.append(
                        {
                            "category": "core_stack_zero_match" if mod == "core_stack_group" else "user_exclusion",
                            "condition_id": res["id"],
                            "reason": res["detail"],
                            "source": "filter-profile.json",
                        }
                    )
                else:
                    tradeoff_notes.append(f"[{mod}] {res['detail']}")
            elif res["status"] == "conditional":
                if mod in ("hard_required", "user_exclusion", "core_stack_group"):
                    cond_reasons.append(
                        {
                            "type": res["substatus"],
                            "condition_id": res["id"],
                            "detail": res["detail"],
                        }
                    )

        missing_axes: list[str] = []
        if phase == "post_research":
            for ax_name, rf_prefix in (("axis1_official", "axis1_red_flag"), ("axis2_metrics", "axis2_red_flag")):
                ax_snap = latest_snaps.get(ax_name)
                if (
                    ax_snap is not None
                    and ax_snap.get("status") == "collected"
                    and int(ax_snap.get("identity_match_count", 0)) >= 2
                ):
                    for idx_rf, rf in enumerate(ax_snap.get("red_flags") or []):
                        src_url = (ax_snap.get("sources") or [{}])[0].get("url", "snapshots.json")
                        disq_reasons.append(
                            {
                                "category": rf["category"],
                                "condition_id": f"{rf_prefix}_{idx_rf}",
                                "reason": rf["reason"],
                                "source": f"{src_url} ({ax_snap['as_of']})",
                            }
                        )
            for ax in VALID_AXES:
                sn = latest_snaps.get(ax)
                if sn is None or sn.get("status") != "collected":
                    missing_axes.append(ax)
                elif snapshot_max_age_days > 0:
                    age = (as_of_d - parse_iso_date(sn["as_of"], "snapshot.as_of")).days
                    if age > snapshot_max_age_days and (cid, ax) not in stale_seen:
                        stale_seen.add((cid, ax))
                        stale_snapshots.append(
                            {
                                "company_id": cid,
                                "axis": ax,
                                "as_of": sn["as_of"],
                                "age_days": age,
                                "max_age_days": snapshot_max_age_days,
                            }
                        )

        req_extracted = bool(posting.get("requirements_extracted", True))
        if not req_extracted:
            needs_extraction.append(posting["posting_id"])

        base_entry = {
            "posting_id": posting["posting_id"],
            "company_id": cid,
            "company_name": comp["canonical_name"],
            "title": posting["title"],
            "wiki_ref": wiki_ref,
            "has_wiki_ref": bool(wiki_ref),
            "tradeoff_notes": tradeoff_notes,
        }

        if disq_reasons:
            disqualified.append(
                {
                    **base_entry,
                    "recoverable": True,
                    "is_one_gap": len(disq_reasons) == 1,
                    "reasons": disq_reasons,
                }
            )
        elif not req_extracted or cond_reasons or (phase == "post_research" and missing_axes):
            if not req_extracted:
                cond_reasons.insert(
                    0,
                    {
                        "type": "needs_condition_extraction",
                        "condition_id": "raw_requirements_text",
                        "detail": "미정형 자유 텍스트 요건 정형화 필요",
                    },
                )
            conditional.append(
                {
                    **base_entry,
                    "conditional_reasons": cond_reasons,
                    "missing_fields": [c["condition_id"] for c in cond_reasons if c["type"] == "unknown"],
                    "missing_axes": missing_axes,
                    "notes": [c["detail"] for c in cond_reasons],
                }
            )
        else:
            passed.append(base_entry)

    # 생존 기업 집약
    company_postings_map: dict[str, list[str]] = {}
    for entry in passed + conditional:
        company_postings_map.setdefault(entry["company_id"], []).append(entry["posting_id"])
    surviving_company_ids = sorted(company_postings_map.keys())

    # 도메인 버킷 집계
    domain_buckets: dict[str, list[str]] = {}
    for cid in surviving_company_ids:
        tags = (store.companies.get(cid) or {}).get("domain_tags") or []
        bucket = tags[0] if tags else "uncategorized"
        domain_buckets.setdefault(bucket, []).append(cid)

    # 사유별 소거 요약
    summary_by_cat: dict[str, dict[str, Any]] = {}
    for item in disqualified:
        for r in item["reasons"]:
            cat = r["category"]
            entry = summary_by_cat.setdefault(cat, {"count": 0, "examples": []})
            entry["count"] += 1
            if len(entry["examples"]) < 3:
                entry["examples"].append(
                    f"{item['company_name']} - {item['title']}: {r['reason']}"
                )

    return {
        "phase": phase,
        "as_of": as_of_str,
        "passed": passed,
        "conditional": conditional,
        "disqualified": disqualified,
        "archived": archived,
        "surviving_company_ids": surviving_company_ids,
        "company_postings_map": company_postings_map,
        "company_wiki_refs": company_wiki_refs,
        "domain_buckets": domain_buckets,
        "needs_pre_research_narrowing": (
            phase == "pre_research" and len(surviving_company_ids) > pre_research_threshold
        ),
        "pre_research_threshold": pre_research_threshold,
        "disqualified_summary_by_category": summary_by_cat,
        "unmatched_condition_keys": sorted(unmatched_keys),
        "needs_condition_extraction": sorted(set(needs_extraction)),
        "stale_snapshots": stale_snapshots,
        "stale_profile_warning": stale_profile_warning,
        "actual_me_digest": actual_me_digest,
    }


def _parse_fact_value(raw_val: str, existing_val: Any, norm_key: str) -> Any:
    s = raw_val.strip()
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low == "null":
        return None
    if re.fullmatch(r"-?\d+", s):
        return int(s)
    if re.fullmatch(r"-?\d+\.\d+", s):
        return float(s)
    if "," in s and (isinstance(existing_val, list) or norm_key.startswith("skill:")):
        return [part.strip() for part in s.split(",") if part.strip()]
    return s


def apply_what_if_patches(
    profile: dict[str, Any],
    *,
    set_facts: list[str] | None = None,
    add_fact_items: list[str] | None = None,
    clear_fact_absents: list[str] | None = None,
    drop_conditions: list[str] | None = None,
    aliases_preset_path: Path | None = None,
) -> dict[str, Any]:
    patched = copy.deepcopy(profile)
    key_aliases, _ = load_key_aliases_preset(
        patched.get("custom_aliases"),
        patched.get("custom_value_aliases"),
        preset_path=aliases_preset_path,
    )
    facts: dict[str, dict[str, Any]] = {}
    for rk, fv in (patched.get("facts") or {}).items():
        facts[normalize_fact_key(rk, key_aliases)] = copy.deepcopy(fv)

    for expr in set_facts or []:
        if "=" not in expr:
            raise PathBoundaryError(f"--set-fact 형식이 잘못되었습니다('key=value' 필요): {expr!r}")
        raw_k, rest = expr.split("=", 1)
        norm_k = normalize_fact_key(raw_k, key_aliases)
        valid_until: str | None = None
        if "|valid_until=" in rest:
            val_part, vu_part = rest.split("|valid_until=", 1)
            valid_until = vu_part.strip()
            parse_iso_date(valid_until, "valid_until")
        else:
            val_part = rest

        existing = facts.get(norm_k) or {}
        parsed_v = _parse_fact_value(val_part, existing.get("value"), norm_k)
        new_entry = dict(existing)
        new_entry["value"] = parsed_v
        if valid_until is not None:
            new_entry["validity"] = "expiring"
            new_entry["valid_until"] = valid_until
        else:
            new_entry.setdefault("validity", "permanent")
            new_entry.setdefault("valid_until", None)
        if parsed_v is not None:
            new_entry["confirmed_absent"] = False
        new_entry.setdefault("source_ref", "what-if")
        facts[norm_k] = new_entry

    for expr in add_fact_items or []:
        if "=" not in expr:
            raise PathBoundaryError(f"--add-fact-item 형식이 잘못되었습니다('key=item' 필요): {expr!r}")
        raw_k, item = expr.split("=", 1)
        norm_k = normalize_fact_key(raw_k, key_aliases)
        item_s = item.strip()
        existing = facts.get(norm_k) or {
            "value": [],
            "validity": "permanent",
            "valid_until": None,
            "confirmed_absent": False,
            "source_ref": "what-if",
        }
        cur_val = existing.get("value")
        if cur_val is None:
            new_list = [item_s]
        elif isinstance(cur_val, list):
            new_list = list(cur_val) + ([item_s] if item_s not in cur_val else [])
        else:
            new_list = [cur_val, item_s]
        existing["value"] = new_list
        existing["confirmed_absent"] = False
        facts[norm_k] = existing

    for raw_k in clear_fact_absents or []:
        norm_k = normalize_fact_key(raw_k, key_aliases)
        if norm_k in facts:
            facts[norm_k]["confirmed_absent"] = False

    patched["facts"] = facts
    if drop_conditions:
        drop_set = set(drop_conditions)
        patched["candidate_conditions"] = [
            c for c in (patched.get("candidate_conditions") or []) if c.get("id") not in drop_set
        ]
    return patched


def simulate_what_if(
    store: MarketStore,
    profile: dict[str, Any],
    *,
    phase: str = "pre_research",
    as_of: str | None = None,
    me_dir: Path | None = None,
    in_scope_company_ids: set[str] | None = None,
    snapshot_max_age_days: int = 90,
    set_facts: list[str] | None = None,
    add_fact_items: list[str] | None = None,
    clear_fact_absents: list[str] | None = None,
    drop_conditions: list[str] | None = None,
    scales_preset_path: Path | None = None,
    aliases_preset_path: Path | None = None,
) -> dict[str, Any]:
    before = run_filter(
        store,
        profile,
        phase=phase,
        as_of=as_of,
        me_dir=me_dir,
        in_scope_company_ids=in_scope_company_ids,
        snapshot_max_age_days=snapshot_max_age_days,
        scales_preset_path=scales_preset_path,
        aliases_preset_path=aliases_preset_path,
    )
    patched = apply_what_if_patches(
        profile,
        set_facts=set_facts,
        add_fact_items=add_fact_items,
        clear_fact_absents=clear_fact_absents,
        drop_conditions=drop_conditions,
        aliases_preset_path=aliases_preset_path,
    )
    after = run_filter(
        store,
        patched,
        phase=phase,
        as_of=as_of,
        me_dir=me_dir,
        in_scope_company_ids=in_scope_company_ids,
        snapshot_max_age_days=snapshot_max_age_days,
        scales_preset_path=scales_preset_path,
        aliases_preset_path=aliases_preset_path,
    )

    def _index(res: dict[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
        m: dict[str, tuple[str, dict[str, Any]]] = {}
        for bname in ("passed", "conditional", "disqualified", "archived"):
            for item in res[bname]:
                m[item["posting_id"]] = (bname, item)
        return m

    b_map = _index(before)
    a_map = _index(after)

    newly_unlocked: list[dict[str, Any]] = []
    for pid, (b_bucket, b_item) in b_map.items():
        if pid not in a_map:
            continue
        a_bucket, a_item = a_map[pid]
        if b_bucket == "disqualified" and a_bucket in ("passed", "conditional"):
            newly_unlocked.append(
                {
                    "posting_id": pid,
                    "company_id": b_item["company_id"],
                    "company_name": b_item["company_name"],
                    "title": b_item["title"],
                    "from_bucket": b_bucket,
                    "to_bucket": a_bucket,
                    "unlocked_reasons": [r["reason"] for r in b_item.get("reasons", [])],
                }
            )
        elif b_bucket == "conditional":
            b_expired = [
                c for c in b_item.get("conditional_reasons", []) if c.get("type") == "expired"
            ]
            if not b_expired:
                continue
            a_expired_ids = {
                c.get("condition_id")
                for c in a_item.get("conditional_reasons", [])
                if c.get("type") == "expired"
            } if a_bucket == "conditional" else set()
            cleared = [c for c in b_expired if c.get("condition_id") not in a_expired_ids]
            if a_bucket == "passed" or (a_bucket == "conditional" and cleared):
                newly_unlocked.append(
                    {
                        "posting_id": pid,
                        "company_id": b_item["company_id"],
                        "company_name": b_item["company_name"],
                        "title": b_item["title"],
                        "from_bucket": "conditional(expired)",
                        "to_bucket": a_bucket,
                        "unlocked_reasons": [c["detail"] for c in cleared],
                    }
                )

    return {
        "phase": phase,
        "as_of": before["as_of"],
        "newly_unlocked_count": len(newly_unlocked),
        "newly_unlocked": newly_unlocked,
        "before_counts": {k: len(before[k]) for k in ("passed", "conditional", "disqualified")},
        "after_counts": {k: len(after[k]) for k in ("passed", "conditional", "disqualified")},
    }
