"""3단 규모 게이트 균등 배치 계획, 슬라이스 생성, 읽기 전용 Map 응답 검증 저장 및 0토큰 병합기."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .contracts import (
    SCHEMA_VERSION,
    SIGNAL_PRIORITY,
    VALID_DISQUALIFY_CATEGORIES,
    VALID_EVIDENCE_AXES,
    VALID_LENSES,
    VALID_LENSES_SET,
    VALID_SIGNALS,
    MarketError,
    PathBoundaryError,
    atomic_write_json,
    check_forbidden_score_keys,
    load_json_checked,
    parse_iso_date,
    today_iso,
    validate_company_id,
)
from .entity_store import MarketStore, select_latest_snapshots


def _partition_2d(ordered_ids: list[str]) -> list[list[str]]:
    """11곳 이상을 목표 배치 크기 4~5, 잔여 균등 분배 하한 3으로 분할한다(예: 11 → 4+4+3)."""
    n = len(ordered_ids)
    k = (n + 4) // 5
    q, r = divmod(n, k)
    batches: list[list[str]] = []
    pos = 0
    for i in range(k):
        size = q + (1 if i < r else 0)
        batches.append(ordered_ids[pos : pos + size])
        pos += size
    return batches


def plan_batches(
    run_dir: Path,
    store: MarketStore,
    company_ids: list[str],
    *,
    run_id: str | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    as_of_str = as_of or today_iso()
    parse_iso_date(as_of_str, "as_of")
    effective_run_id = run_id or run_dir.name

    deduped: list[str] = []
    seen: set[str] = set()
    for cid in company_ids:
        validate_company_id(cid)
        if cid not in seen:
            seen.add(cid)
            deduped.append(cid)

    count = len(deduped)
    if count == 0:
        return {
            "run_id": effective_run_id,
            "mode": "empty",
            "company_count": 0,
            "batches": [],
            "manifest_path": None,
        }
    if count <= 4:
        return {
            "run_id": effective_run_id,
            "mode": "serial",
            "company_count": count,
            "company_ids": deduped,
            "batches": [],
            "manifest_path": None,
        }

    def _sort_key(cid: str) -> tuple[str, str]:
        comp = store.companies.get(cid) or {}
        tags = comp.get("domain_tags") or []
        primary = tags[0] if tags else "uncategorized"
        return (primary, cid)

    ordered = sorted(deduped, key=_sort_key)
    if count <= 10:
        mode = "1d_lenses"
        groups = [ordered]
    else:
        mode = "2d_batches"
        groups = _partition_2d(ordered)

    slices_dir = run_dir / "slices"
    slices_dir.mkdir(parents=True, exist_ok=True)
    batches_meta: list[dict[str, Any]] = []

    for bidx, group in enumerate(groups, start=1):
        slice_rel = f"slices/b{bidx:02d}.json"
        slice_path = run_dir / slice_rel
        slice_companies: dict[str, Any] = {}
        slice_postings: list[dict[str, Any]] = []
        slice_snapshots: dict[str, dict[str, Any]] = {}
        for cid in group:
            comp = dict(store.companies.get(cid) or {"company_id": cid, "canonical_name": cid, "domain_tags": [], "wiki_ref": None})
            comp["has_wiki_ref"] = bool(comp.get("wiki_ref"))
            slice_companies[cid] = comp
            for p in store.postings:
                if p.get("company_id") == cid and p.get("status") != "archived":
                    slice_postings.append(p)
            slice_snapshots[cid] = select_latest_snapshots(store.snapshots, cid, as_of_str)

        atomic_write_json(
            slice_path,
            {
                "schema_version": SCHEMA_VERSION,
                "run_id": effective_run_id,
                "batch_index": bidx,
                "as_of": as_of_str,
                "company_ids": group,
                "companies": slice_companies,
                "postings": slice_postings,
                "snapshots": slice_snapshots,
            },
        )
        batches_meta.append(
            {
                "batch_index": bidx,
                "company_ids": group,
                "slice_path": slice_rel,
            }
        )

    manifest = {
        "schema_version": SCHEMA_VERSION,
        "run_id": effective_run_id,
        "mode": mode,
        "as_of": as_of_str,
        "lenses": list(VALID_LENSES),
        "batches": batches_meta,
    }
    manifest_path = run_dir / "manifest.json"
    atomic_write_json(manifest_path, manifest)
    return {
        "run_id": effective_run_id,
        "mode": mode,
        "company_count": count,
        "batch_count": len(batches_meta),
        "batches": batches_meta,
        "manifest_path": str(manifest_path),
    }


def _demote_red_flag_record(
    rec: dict[str, Any],
    *,
    company_id: str,
    latest_axis2: dict[str, Any] | None,
    label: str,
) -> str | None:
    """red_flag 근거 위반 ①②③을 검사하고 위반 시 caution으로 강등한다."""
    if rec.get("signal") != "red_flag":
        return None
    cat = rec.get("disqualify_category")
    axis = rec.get("evidence_axis")
    basis = str(rec.get("disqualify_basis") or "").strip()

    reason: str | None = None
    if cat not in VALID_DISQUALIFY_CATEGORIES or axis not in VALID_EVIDENCE_AXES or not basis:
        reason = "red_flag 필수 구조 근거(disqualify_category 5사유·evidence_axis·disqualify_basis) 누락 또는 허용 외 값"
    elif axis == "axis3_reviews":
        reason = "3축(axis3_reviews) 단독 평판은 객관 1차 소거 근거로 허용되지 않음"
    elif cat == "axis2_contradiction" or axis == "axis2_metrics":
        if (
            latest_axis2 is None
            or latest_axis2.get("status") != "collected"
            or int(latest_axis2.get("identity_match_count", 0)) < 2
        ):
            reason = f"2축({company_id}) 동명이사 미확정(identity_match_count 2 미만) 또는 2축 스냅샷 부재"

    if reason is not None:
        rec["signal"] = "caution"
        rec["demoted_from"] = "red_flag"
        rec["demotion_reason"] = reason
        return f"[{label}] red_flag → caution 기계 강등: {reason}"
    return None


def validate_and_normalize_map_payload(
    raw_payload: Any,
    *,
    lens: str,
    batch_index: int,
    store: MarketStore,
    as_of: str,
) -> tuple[dict[str, Any], list[str]]:
    if lens not in VALID_LENSES_SET:
        raise PathBoundaryError(f"허용되지 않은 lens입니다: {lens!r}")
    if isinstance(batch_index, bool) or not isinstance(batch_index, int) or batch_index < 1:
        raise PathBoundaryError(f"--batch는 1 이상의 정수여야 합니다: {batch_index!r}")
    if not isinstance(raw_payload, dict):
        raise MarketError("Map 응답 최상위 JSON은 객체여야 합니다.")

    if "schema_version" in raw_payload and (
        isinstance(raw_payload["schema_version"], bool) or raw_payload["schema_version"] != SCHEMA_VERSION
    ):
        raise MarketError(
            f"Map 응답 schema_version은 {SCHEMA_VERSION}이어야 합니다(실제: {raw_payload['schema_version']!r})."
        )
    if "lens" in raw_payload and raw_payload["lens"] != lens:
        raise MarketError(f"Map 응답 lens({raw_payload['lens']!r})가 --lens({lens!r})와 다릅니다.")
    if "batch_index" in raw_payload and (
        isinstance(raw_payload["batch_index"], bool) or raw_payload["batch_index"] != batch_index
    ):
        raise MarketError(
            f"Map 응답 batch_index({raw_payload['batch_index']!r})가 --batch({batch_index!r})와 다릅니다."
        )

    forbidden = check_forbidden_score_keys(raw_payload)
    if forbidden:
        raise MarketError(f"Map 응답에 금지된 점수·서열 키가 포함되어 있습니다: {', '.join(forbidden)}")

    items = raw_payload.get("items")
    if not isinstance(items, list):
        raise MarketError("Map 응답에 'items' 리스트가 필요합니다.")

    payload = copy.deepcopy(raw_payload)
    payload["schema_version"] = SCHEMA_VERSION
    payload["lens"] = lens
    payload["batch_index"] = batch_index

    warnings: list[str] = []
    seen_cids: set[str] = set()
    for idx, item in enumerate(payload["items"]):
        if not isinstance(item, dict):
            raise MarketError(f"Map items[{idx}]는 객체여야 합니다.")
        cid = item.get("company_id")
        if not isinstance(cid, str) or not cid.strip():
            raise MarketError(f"Map items[{idx}].company_id가 필요합니다.")
        validate_company_id(cid)
        if cid in seen_cids:
            raise MarketError(f"Map items 내 중복된 company_id가 있습니다: {cid!r}")
        seen_cids.add(cid)
        sig = item.get("signal")
        if sig not in VALID_SIGNALS:
            raise MarketError(f"Map items[{idx}].signal 허용 외 값: {sig!r}")

        latest_axis2 = select_latest_snapshots(store.snapshots, cid, as_of).get("axis2_metrics")
        warn = _demote_red_flag_record(
            item,
            company_id=cid,
            latest_axis2=latest_axis2,
            label=f"{lens}:b{batch_index:02d}:{cid}",
        )
        if warn:
            warnings.append(warn)

        pnotes = item.get("posting_notes")
        if pnotes is not None:
            if not isinstance(pnotes, list):
                raise MarketError(f"Map items[{idx}].posting_notes는 리스트여야 합니다.")
            for pidx, pnote in enumerate(pnotes):
                if not isinstance(pnote, dict):
                    raise MarketError(f"Map items[{idx}].posting_notes[{pidx}]는 객체여야 합니다.")
                psig = pnote.get("signal")
                if psig not in VALID_SIGNALS:
                    raise MarketError(
                        f"Map items[{idx}].posting_notes[{pidx}].signal 허용 외 값: {psig!r}"
                    )
                pwarn = _demote_red_flag_record(
                    pnote,
                    company_id=cid,
                    latest_axis2=latest_axis2,
                    label=f"{lens}:b{batch_index:02d}:{cid}:{pnote.get('posting_id', pidx)}",
                )
                if pwarn:
                    warnings.append(pwarn)

    return payload, warnings


def save_map_response(
    run_dir: Path,
    store: MarketStore,
    *,
    lens: str,
    batch_index: int,
    raw_text: str,
    as_of: str | None = None,
) -> dict[str, Any]:
    as_of_str = as_of or today_iso()
    parse_iso_date(as_of_str, "as_of")
    try:
        raw_payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise MarketError(f"Map 입력 JSON 구문이 손상되었습니다: {exc}") from exc

    normalized, warnings = validate_and_normalize_map_payload(
        raw_payload,
        lens=lens,
        batch_index=batch_index,
        store=store,
        as_of=as_of_str,
    )
    out_path = run_dir / "map" / f"{lens}_b{batch_index:02d}.json"
    atomic_write_json(out_path, normalized)
    return {
        "saved_path": str(out_path),
        "lens": lens,
        "batch_index": batch_index,
        "item_count": len(normalized["items"]),
        "demotion_warnings": warnings,
    }


def merge_run(
    run_dir: Path,
    store: MarketStore,
    *,
    filter_output: dict[str, Any] | None = None,
    reduce_threshold: int = 12,
    as_of: str | None = None,
) -> dict[str, Any]:
    manifest_path = run_dir / "manifest.json"
    manifest = load_json_checked(manifest_path, expected_version=SCHEMA_VERSION, label="manifest.json")
    for req_key in ("run_id", "mode", "as_of", "lenses", "batches"):
        if req_key not in manifest:
            raise MarketError(f"manifest.json 필수 키 누락: {req_key}")

    as_of_str = as_of or manifest.get("as_of") or today_iso()
    parse_iso_date(as_of_str, "as_of")

    lenses = list(manifest["lenses"])
    batches = list(manifest["batches"])
    expected_companies: list[str] = []
    for b in batches:
        expected_companies.extend(b.get("company_ids") or [])

    missing_batches: list[str] = []
    invalid_files: list[dict[str, str]] = []
    demotion_warnings: list[str] = []
    batch_signal_counts: dict[str, dict[str, int]] = {}
    per_company: dict[str, dict[str, Any]] = {}

    for cid in expected_companies:
        comp = store.companies.get(cid) or {"company_id": cid, "canonical_name": cid, "domain_tags": [], "wiki_ref": None}
        per_company[cid] = {
            "company_id": cid,
            "company_name": comp["canonical_name"],
            "domain_tag": (comp.get("domain_tags") or ["uncategorized"])[0],
            "wiki_ref": comp.get("wiki_ref"),
            "has_wiki_ref": bool(comp.get("wiki_ref")),
            "lenses": {},
            "posting_notes": [],
        }

    for b in batches:
        bidx = int(b["batch_index"])
        b_key = f"b{bidx:02d}"
        counts = batch_signal_counts.setdefault(
            b_key, {"clear": 0, "caution": 0, "red_flag": 0, "insufficient_data": 0}
        )
        for lens in lenses:
            map_path = run_dir / "map" / f"{lens}_b{bidx:02d}.json"
            if not map_path.exists():
                missing_batches.append(f"{lens}_b{bidx:02d}")
                continue
            try:
                raw_obj = load_json_checked(map_path, expected_version=SCHEMA_VERSION, label=map_path.name)
                norm_obj, warns = validate_and_normalize_map_payload(
                    raw_obj,
                    lens=lens,
                    batch_index=bidx,
                    store=store,
                    as_of=as_of_str,
                )
                demotion_warnings.extend(warns)
            except MarketError as exc:
                invalid_files.append({"file": str(map_path), "error": str(exc)})
                continue

            for item in norm_obj["items"]:
                cid = item["company_id"]
                if cid not in per_company:
                    comp = store.companies.get(cid) or {"company_id": cid, "canonical_name": cid, "domain_tags": [], "wiki_ref": None}
                    per_company[cid] = {
                        "company_id": cid,
                        "company_name": comp["canonical_name"],
                        "domain_tag": (comp.get("domain_tags") or ["uncategorized"])[0],
                        "wiki_ref": comp.get("wiki_ref"),
                        "has_wiki_ref": bool(comp.get("wiki_ref")),
                        "lenses": {},
                        "posting_notes": [],
                    }
                sig = item["signal"]
                counts[sig] = counts.get(sig, 0) + 1
                per_company[cid]["lenses"][lens] = item
                for pnote in item.get("posting_notes") or []:
                    per_company[cid]["posting_notes"].append({"lens": lens, **pnote})

    red_flag_eliminated: list[dict[str, Any]] = []
    lens_conflict: list[dict[str, Any]] = []
    clean_pass: list[dict[str, Any]] = []

    for cid in sorted(per_company.keys()):
        entry = per_company[cid]
        lens_items = list(entry["lenses"].values())
        pnotes = entry["posting_notes"]

        valid_red_flags = [it for it in lens_items if it.get("signal") == "red_flag"]
        pnote_red_or_caution = [pn for pn in pnotes if pn.get("signal") in ("caution", "red_flag")]
        missing_lenses = [ln for ln in lenses if ln not in entry["lenses"]]
        has_non_clear_lens = (
            any(it.get("signal") != "clear" for it in lens_items)
            or not lens_items
            or bool(missing_lenses)
        )

        if valid_red_flags:
            red_flag_eliminated.append({**entry, "recoverable": True})
        elif has_non_clear_lens or pnote_red_or_caution:
            if missing_lenses:
                lens_conflict.append({**entry, "missing_lenses": missing_lenses})
            else:
                lens_conflict.append(entry)
        else:
            clean_pass.append(entry)

    one_gap_disqualified: list[dict[str, Any]] = []
    if filter_output and isinstance(filter_output.get("disqualified"), list):
        for ditem in filter_output["disqualified"]:
            reasons = ditem.get("reasons") or []
            if len(reasons) == 1:
                one_gap_disqualified.append(
                    {
                        "posting_id": ditem.get("posting_id"),
                        "company_id": ditem.get("company_id"),
                        "company_name": ditem.get("company_name"),
                        "title": ditem.get("title"),
                        "reason": reasons[0],
                    }
                )

    surviving_after_merge = clean_pass + lens_conflict
    domain_buckets: dict[str, list[str]] = {}
    for entry in surviving_after_merge:
        domain_buckets.setdefault(entry["domain_tag"], []).append(entry["company_id"])

    merged = {
        "schema_version": SCHEMA_VERSION,
        "run_id": manifest["run_id"],
        "mode": manifest["mode"],
        "as_of": as_of_str,
        "missing_batches": missing_batches,
        "invalid_files": invalid_files,
        "demotion_warnings": demotion_warnings,
        "buckets": {
            "red_flag_eliminated": red_flag_eliminated,
            "lens_conflict": lens_conflict,
            "clean_pass": clean_pass,
        },
        "counts": {
            "red_flag_eliminated": len(red_flag_eliminated),
            "lens_conflict": len(lens_conflict),
            "clean_pass": len(clean_pass),
        },
        "review_hints": {
            "batch_signal_counts": batch_signal_counts,
            "one_gap_disqualified": one_gap_disqualified,
        },
        "domain_buckets": domain_buckets,
        "needs_second_stage_reduce": len(surviving_after_merge) > reduce_threshold,
        "reduce_threshold": reduce_threshold,
    }
    atomic_write_json(run_dir / "merged.json", merged)
    return merged
