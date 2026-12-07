"""3계층 외부 시장 JSON 사이드카 저장소, 입력 어댑터(JSON/CSV·TSV), 승격 번들 및 위키 연결 모듈."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path
import re
from typing import Any

from .contracts import (
    ALLOWED_IDENTIFIERS,
    SCHEMA_VERSION,
    VALID_AXES,
    VALID_AXES_SET,
    VALID_RED_FLAG_CATEGORIES,
    VALID_SNAPSHOT_STATUSES,
    MarketError,
    atomic_write_json,
    atomic_write_text,
    generate_company_id,
    generate_posting_id,
    load_json_checked,
    make_dedupe_key,
    normalize_company_name,
    parse_iso_date,
    resolve_project_subpath,
    today_iso,
    validate_company_id,
    validate_condition_node,
)

_URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)


def _dedupe_str_list(items: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in items:
        s = str(raw).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _split_multi(raw: str) -> list[str]:
    if not raw:
        return []
    parts = re.split(r"[;|]", raw)
    return _dedupe_str_list(parts)


def _parse_optional_float(raw: str, col: str) -> float | None:
    s = str(raw or "").strip()
    if not s:
        return None
    try:
        return float(s)
    except ValueError as exc:
        raise MarketError(f"CSV '{col}' 열은 숫자여야 합니다: {raw!r}") from exc


def _normalize_deadline(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s or s.lower() == "unknown":
        return "unknown"
    if s.lower() == "rolling":
        return "rolling"
    parse_iso_date(s, "deadline")
    return s


def _is_expired(deadline: str, as_of: str) -> bool:
    if deadline in ("unknown", "rolling"):
        return False
    return parse_iso_date(deadline, "deadline") < parse_iso_date(as_of, "as_of")


def _merge_deadline(old_dl: str, new_dl: str) -> str:
    if old_dl == "unknown":
        return new_dl
    if new_dl == "unknown":
        return old_dl
    if old_dl == "rolling" and new_dl == "rolling":
        return "rolling"
    if old_dl == "rolling":
        return new_dl
    if new_dl == "rolling":
        return old_dl
    return new_dl if parse_iso_date(new_dl) > parse_iso_date(old_dl) else old_dl


def _validate_red_flags(axis: str, red_flags: Any, sources: Any) -> list[dict[str, str]]:
    if red_flags is None:
        return []
    if not isinstance(red_flags, list):
        raise MarketError("snapshot.red_flags는 리스트여야 합니다.")
    if not red_flags:
        return []
    if axis == "axis3_reviews":
        raise MarketError("3축(axis3_reviews) 스냅샷에는 red_flags를 기록할 수 없습니다(tradeoff_notes 사용).")
    valid_urls = []
    if isinstance(sources, list):
        for src in sources:
            if isinstance(src, dict) and isinstance(src.get("url"), str) and _URL_RE.match(src["url"].strip()):
                valid_urls.append(src["url"].strip())
    if not valid_urls:
        raise MarketError("red_flags가 비어 있지 않으면 sources에 유효한 출처 URL(http/https) 1건 이상이 필수입니다.")

    normalized: list[dict[str, str]] = []
    for rf in red_flags:
        if isinstance(rf, str):
            reason = rf.strip()
            if not reason:
                raise MarketError("red_flags 사유 문자열이 비어 있습니다.")
            normalized.append({"category": "danger_signal", "reason": reason})
        elif isinstance(rf, dict):
            cat = rf.get("category", "danger_signal")
            reason = str(rf.get("reason", "")).strip()
            if cat not in VALID_RED_FLAG_CATEGORIES:
                raise MarketError(f"허용되지 않은 red_flag category입니다: {cat!r}")
            if not reason:
                raise MarketError("red_flags 항목에 비어 있지 않은 reason이 필요합니다.")
            normalized.append({"category": cat, "reason": reason})
        else:
            raise MarketError(f"red_flags 항목 형식이 잘못되었습니다: {rf!r}")
    return normalized


class MarketStore:
    """career/market/ 3계층 외부 JSON 사이드카 관리자."""

    def __init__(
        self,
        market_dir: Path,
        companies: dict[str, dict[str, Any]],
        postings: list[dict[str, Any]],
        snapshots: dict[str, list[dict[str, Any]]],
    ) -> None:
        self.market_dir = market_dir
        self.companies = companies
        self.postings = postings
        self.snapshots = snapshots

    @classmethod
    def load(cls, market_dir: Path) -> "MarketStore":
        companies_path = market_dir / "companies.json"
        postings_path = market_dir / "postings.json"
        snapshots_path = market_dir / "snapshots.json"

        companies: dict[str, dict[str, Any]] = {}
        postings: list[dict[str, Any]] = []
        snapshots: dict[str, list[dict[str, Any]]] = {}

        if companies_path.exists():
            obj = load_json_checked(companies_path, label="companies.json")
            raw_c = obj.get("companies")
            if not isinstance(raw_c, dict):
                raise MarketError("companies.json에 'companies' 객체가 필요합니다.")
            for cid, cdata in raw_c.items():
                validate_company_id(cid)
                if not isinstance(cdata, dict):
                    raise MarketError(f"companies.json[{cid}] 항목이 객체가 아닙니다.")
                companies[cid] = cdata

        if postings_path.exists():
            obj = load_json_checked(postings_path, label="postings.json")
            raw_p = obj.get("postings")
            if not isinstance(raw_p, list):
                raise MarketError("postings.json에 'postings' 리스트가 필요합니다.")
            for idx, pdata in enumerate(raw_p):
                if not isinstance(pdata, dict):
                    raise MarketError(f"postings.json[{idx}] 항목이 객체가 아닙니다.")
                for cidx, cond in enumerate(pdata.get("conditions", [])):
                    validate_condition_node(cond, f"postings[{idx}].conditions[{cidx}]")
                postings.append(pdata)

        if snapshots_path.exists():
            obj = load_json_checked(snapshots_path, label="snapshots.json")
            raw_s = obj.get("snapshots")
            if not isinstance(raw_s, dict):
                raise MarketError("snapshots.json에 'snapshots' 객체가 필요합니다.")
            for cid, slist in raw_s.items():
                validate_company_id(cid)
                if not isinstance(slist, list):
                    raise MarketError(f"snapshots.json[{cid}] 항목이 리스트가 아닙니다.")
                snapshots[cid] = slist

        return cls(market_dir, companies, postings, snapshots)

    def save(self) -> None:
        self.market_dir.mkdir(parents=True, exist_ok=True)
        atomic_write_json(
            self.market_dir / "companies.json",
            {"schema_version": SCHEMA_VERSION, "companies": self.companies},
        )
        atomic_write_json(
            self.market_dir / "postings.json",
            {"schema_version": SCHEMA_VERSION, "postings": self.postings},
        )
        atomic_write_json(
            self.market_dir / "snapshots.json",
            {"schema_version": SCHEMA_VERSION, "snapshots": self.snapshots},
        )

    def _find_matching_company_id(
        self,
        *,
        company_id: str | None,
        canonical_name: str,
        aliases: list[str],
        identifiers: dict[str, Any],
    ) -> str | None:
        if company_id and company_id in self.companies:
            return company_id

        cand_domain = str(identifiers.get("domain") or "").strip().lower()
        cand_biz = re.sub(r"[\s-]+", "", str(identifiers.get("biz_reg_no") or "").strip())
        cand_names = {normalize_company_name(canonical_name)}
        for al in aliases:
            n = normalize_company_name(al)
            if n:
                cand_names.add(n)
        cand_names.discard("")

        for cid, existing in self.companies.items():
            ex_id = existing.get("identifiers") or {}
            ex_domain = str(ex_id.get("domain") or "").strip().lower()
            ex_biz = re.sub(r"[\s-]+", "", str(ex_id.get("biz_reg_no") or "").strip())
            if cand_domain and ex_domain and cand_domain == ex_domain:
                return cid
            if cand_biz and ex_biz and cand_biz == ex_biz:
                return cid
            ex_names = {normalize_company_name(existing.get("canonical_name", ""))}
            for al in existing.get("aliases", []):
                n = normalize_company_name(al)
                if n:
                    ex_names.add(n)
            if cand_names & ex_names:
                return cid
        return None

    def upsert_company(self, rec: dict[str, Any], as_of: str) -> tuple[str, bool]:
        if not isinstance(rec, dict):
            raise MarketError("company 항목은 객체여야 합니다.")
        raw_cid = rec.get("company_id")
        if raw_cid is not None:
            raw_cid = validate_company_id(str(raw_cid).strip())
        canonical_name = str(rec.get("canonical_name") or rec.get("company_name") or "").strip()
        if not canonical_name and raw_cid and raw_cid in self.companies:
            canonical_name = self.companies[raw_cid]["canonical_name"]
        if not canonical_name:
            raise MarketError("company 항목에 canonical_name(또는 company_name)이 필요합니다.")

        aliases = _dedupe_str_list(list(rec.get("aliases") or []) + [canonical_name])
        identifiers = dict(rec.get("identifiers") or {})
        domain_tags = _dedupe_str_list(list(rec.get("domain_tags") or []))
        updated_at = str(rec.get("updated_at") or as_of).strip()
        parse_iso_date(updated_at, "updated_at")

        matched_cid = self._find_matching_company_id(
            company_id=raw_cid,
            canonical_name=canonical_name,
            aliases=aliases,
            identifiers=identifiers,
        )
        if matched_cid is not None:
            ex = self.companies[matched_cid]
            ex["aliases"] = _dedupe_str_list(list(ex.get("aliases") or []) + aliases)
            merged_ids = dict(ex.get("identifiers") or {})
            for k, v in identifiers.items():
                if v is not None and str(v).strip():
                    merged_ids[k] = v
            ex["identifiers"] = merged_ids
            ex["domain_tags"] = _dedupe_str_list(list(ex.get("domain_tags") or []) + domain_tags)
            if rec.get("wiki_ref"):
                ex["wiki_ref"] = str(rec["wiki_ref"]).strip()
            if rec.get("source_ref") and not ex.get("source_ref"):
                ex["source_ref"] = rec["source_ref"]
            ex["updated_at"] = max(ex.get("updated_at", updated_at), updated_at)
            return matched_cid, False

        cid = raw_cid or generate_company_id(canonical_name)
        validate_company_id(cid)
        if cid in self.companies:
            digest = hashlib.sha256(normalize_company_name(canonical_name).encode("utf-8")).hexdigest()[:8]
            base_slug = cid[:55].rstrip("_-") or "co"
            candidate = f"{base_slug}-{digest}"
            seq = 2
            while candidate in self.companies:
                candidate = f"{base_slug[:50]}-{digest}-{seq}"
                seq += 1
            cid = candidate
            validate_company_id(cid)
        entry: dict[str, Any] = {
            "company_id": cid,
            "canonical_name": canonical_name,
            "aliases": aliases,
            "identifiers": identifiers,
            "domain_tags": domain_tags,
            "wiki_ref": str(rec["wiki_ref"]).strip() if rec.get("wiki_ref") else None,
            "source_ref": rec.get("source_ref"),
            "updated_at": updated_at,
        }
        self.companies[cid] = entry
        return cid, True

    def upsert_posting(
        self,
        rec: dict[str, Any],
        as_of: str,
        company_alias_map: dict[str, str] | None = None,
    ) -> tuple[str, bool]:
        if not isinstance(rec, dict):
            raise MarketError("posting 항목은 객체여야 합니다.")
        raw_cid = rec.get("company_id")
        cname = str(rec.get("company_name") or "").strip()
        cid: str | None = None
        if raw_cid is not None:
            raw_cid_s = str(raw_cid).strip()
            if company_alias_map and raw_cid_s in company_alias_map:
                cid = company_alias_map[raw_cid_s]
            else:
                cid = validate_company_id(raw_cid_s)
        if cid is None or cid not in self.companies:
            if cname:
                cid, _ = self.upsert_company({"company_id": cid, "canonical_name": cname}, as_of)
            elif cid is not None:
                raise MarketError(f"posting이 참조하는 company_id가 companies에 없습니다: {cid!r}")
            else:
                raise MarketError("posting에 company_id 또는 company_name이 필요합니다.")

        title = str(rec.get("title") or "").strip()
        if not title:
            raise MarketError("posting에 title이 필요합니다.")
        collected_at = str(rec.get("collected_at") or as_of).strip()
        parse_iso_date(collected_at, "collected_at")
        deadline = _normalize_deadline(rec.get("deadline"))

        raw_status = str(rec.get("status") or "active").strip()
        if raw_status not in ("active", "archived"):
            raise MarketError(f"허용되지 않은 posting status입니다: {raw_status!r}")
        status = "archived" if (raw_status == "archived" or _is_expired(deadline, as_of)) else "active"

        conditions = list(rec.get("conditions") or [])
        for cidx, cond in enumerate(conditions):
            validate_condition_node(cond, f"posting({title}).conditions[{cidx}]")

        attributes = dict(rec.get("attributes") or {})
        raw_req_text = rec.get("raw_requirements_text")
        if raw_req_text is not None:
            raw_req_text = str(raw_req_text).strip() or None
        if isinstance(rec.get("requirements_extracted"), bool):
            req_extracted = rec["requirements_extracted"]
        else:
            req_extracted = raw_req_text is None

        dedupe_key = make_dedupe_key(cid, title)
        source_url = str(rec.get("source_url") or "").strip()
        source_urls = _dedupe_str_list(
            ([source_url] if source_url else []) + list(rec.get("source_urls") or [])
        )

        existing: dict[str, Any] | None = None
        for p in self.postings:
            if p.get("dedupe_key") == dedupe_key and p.get("status") != "archived":
                existing = p
                break

        if existing is not None:
            existing["deadline"] = _merge_deadline(existing.get("deadline", "unknown"), deadline)
            existing["collected_at"] = max(existing.get("collected_at", collected_at), collected_at)
            existing["status"] = (
                "archived"
                if (raw_status == "archived" or _is_expired(existing["deadline"], as_of))
                else "active"
            )
            existing["source_urls"] = _dedupe_str_list(list(existing.get("source_urls") or []) + source_urls)
            if source_url and not existing.get("source_url"):
                existing["source_url"] = source_url
            if rec.get("source_portal") and not existing.get("source_portal"):
                existing["source_portal"] = str(rec["source_portal"]).strip()
            ex_attrs = dict(existing.get("attributes") or {})
            for k, v in attributes.items():
                if v is not None:
                    if isinstance(v, list) and isinstance(ex_attrs.get(k), list):
                        ex_attrs[k] = _dedupe_str_list(ex_attrs[k] + v)
                    else:
                        ex_attrs[k] = v
            existing["attributes"] = ex_attrs
            if conditions:
                existing["conditions"] = conditions
            if rec.get("notes_text"):
                existing["notes_text"] = str(rec["notes_text"]).strip()
            if raw_req_text is not None:
                existing["raw_requirements_text"] = raw_req_text
                if isinstance(rec.get("requirements_extracted"), bool):
                    existing["requirements_extracted"] = rec["requirements_extracted"]
                elif conditions:
                    existing["requirements_extracted"] = True
                else:
                    existing["requirements_extracted"] = False
            else:
                if isinstance(rec.get("requirements_extracted"), bool):
                    existing["requirements_extracted"] = rec["requirements_extracted"]
                elif existing.get("raw_requirements_text") and conditions:
                    existing["requirements_extracted"] = True
            if rec.get("source_ref"):
                existing["source_ref"] = rec["source_ref"]
            return str(existing["posting_id"]), False

        posting_id = str(rec.get("posting_id") or "").strip() or generate_posting_id(dedupe_key, collected_at)
        entry: dict[str, Any] = {
            "posting_id": posting_id,
            "company_id": cid,
            "title": title,
            "dedupe_key": dedupe_key,
            "source_url": source_url,
            "source_urls": source_urls,
            "source_portal": str(rec.get("source_portal") or "").strip(),
            "collected_at": collected_at,
            "deadline": deadline,
            "status": status,
            "attributes": attributes,
            "conditions": conditions,
            "notes_text": str(rec.get("notes_text") or "").strip() or None,
            "raw_requirements_text": raw_req_text,
            "requirements_extracted": req_extracted,
            "source_ref": rec.get("source_ref") or source_url or None,
        }
        self.postings.append(entry)
        return posting_id, True

    def upsert_snapshot(
        self,
        rec: dict[str, Any],
        as_of: str,
        company_alias_map: dict[str, str] | None = None,
    ) -> bool:
        if not isinstance(rec, dict):
            raise MarketError("snapshot 항목은 객체여야 합니다.")
        raw_cid = str(rec.get("company_id") or "").strip()
        if not raw_cid:
            raise MarketError("snapshot에 company_id가 필요합니다.")
        cid = company_alias_map.get(raw_cid, raw_cid) if company_alias_map else raw_cid
        validate_company_id(cid)
        if cid not in self.companies:
            raise MarketError(f"snapshot이 참조하는 company_id가 companies에 없습니다: {cid!r}")

        axis = str(rec.get("axis") or "").strip()
        if axis not in VALID_AXES_SET:
            raise MarketError(f"허용되지 않은 snapshot axis입니다: {axis!r}")
        snap_as_of = str(rec.get("as_of") or as_of).strip()
        parse_iso_date(snap_as_of, "snapshot.as_of")
        status = str(rec.get("status") or "").strip()
        if status not in VALID_SNAPSHOT_STATUSES:
            raise MarketError(f"허용되지 않은 snapshot status입니다: {status!r}")

        raw_matched = rec.get("matched_identifiers") or []
        if not isinstance(raw_matched, list):
            raise MarketError("snapshot.matched_identifiers는 리스트여야 합니다.")
        valid_ids = sorted(
            {str(x).strip().lower() for x in raw_matched if str(x).strip()} & ALLOWED_IDENTIFIERS
        )
        identity_match_count = len(valid_ids)

        sources = rec.get("sources") or []
        if not isinstance(sources, list):
            raise MarketError("snapshot.sources는 리스트여야 합니다.")
        red_flags = _validate_red_flags(axis, rec.get("red_flags"), sources)

        metrics = rec.get("metrics")
        if metrics is not None and not isinstance(metrics, dict):
            raise MarketError("snapshot.metrics는 객체여야 합니다.")
        tradeoff_notes = rec.get("tradeoff_notes") or []
        if not isinstance(tradeoff_notes, list):
            raise MarketError("snapshot.tradeoff_notes는 리스트여야 합니다.")

        entry: dict[str, Any] = {
            "company_id": cid,
            "axis": axis,
            "as_of": snap_as_of,
            "status": status,
            "matched_identifiers": valid_ids,
            "identity_match_count": identity_match_count,
            "metrics": dict(metrics) if metrics is not None else None,
            "summary": str(rec.get("summary") or "").strip(),
            "sources": sources,
            "source_ref": rec.get("source_ref"),
            "red_flags": red_flags,
            "tradeoff_notes": [str(x) for x in tradeoff_notes],
        }

        bucket = self.snapshots.setdefault(cid, [])
        for idx, ex in enumerate(bucket):
            if ex.get("axis") == axis and ex.get("as_of") == snap_as_of and ex.get("status") == status:
                bucket[idx] = entry
                return False
        bucket.append(entry)
        bucket.sort(key=lambda s: (s.get("as_of", ""), s.get("axis", "")))
        return True

    def archive_expired(self, as_of: str) -> int:
        archived_count = 0
        for p in self.postings:
            if p.get("status") == "active" and _is_expired(p.get("deadline", "unknown"), as_of):
                p["status"] = "archived"
                archived_count += 1
        return archived_count


def select_latest_snapshots(
    snapshots_by_company: dict[str, list[dict[str, Any]]],
    company_id: str,
    as_of: str,
) -> dict[str, dict[str, Any]]:
    """동일 (company_id, axis)에서 as_of <= 기준일 중 최신 1건(동률 시 collected 우선)을 선정한다."""
    as_of_d = parse_iso_date(as_of, "as_of")
    latest: dict[str, dict[str, Any]] = {}
    for snap in snapshots_by_company.get(company_id, []):
        axis = snap.get("axis")
        if axis not in VALID_AXES_SET:
            continue
        snap_d = parse_iso_date(snap.get("as_of", ""), "snapshot.as_of")
        if snap_d > as_of_d:
            continue
        cur = latest.get(axis)
        if cur is None:
            latest[axis] = snap
            continue
        cur_d = parse_iso_date(cur["as_of"], "snapshot.as_of")
        if snap_d > cur_d:
            latest[axis] = snap
        elif snap_d == cur_d and snap.get("status") == "collected" and cur.get("status") != "collected":
            latest[axis] = snap
    return latest


def parse_ingest_json_text(raw_text: str) -> dict[str, Any]:
    try:
        obj = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise MarketError(f"ingest JSON 구문이 손상되었습니다: {exc}") from exc
    if not isinstance(obj, dict):
        raise MarketError("ingest JSON 최상위는 객체(dict)여야 합니다.")
    ver = obj.get("schema_version")
    if isinstance(ver, bool) or ver != SCHEMA_VERSION:
        raise MarketError(
            f"ingest JSON의 schema_version은 {SCHEMA_VERSION}이어야 합니다(실제: {ver!r})."
        )
    if not any(k in obj for k in ("companies", "postings", "snapshots")):
        raise MarketError("ingest JSON에는 companies, postings, snapshots 중 하나 이상이 필요합니다.")
    return obj


def parse_ingest_csv_text(raw_text: str, as_of: str) -> dict[str, Any]:
    cleaned = raw_text.lstrip("\ufeff")
    lines = [ln for ln in cleaned.splitlines() if ln.strip()]
    if not lines:
        raise MarketError("CSV/TSV 입력이 비어 있습니다.")
    delimiter = "\t" if "\t" in lines[0] else ","
    reader = csv.DictReader(io.StringIO(cleaned), delimiter=delimiter)
    if not reader.fieldnames:
        raise MarketError("CSV/TSV 헤더를 읽을 수 없습니다.")
    headers = {h.strip() for h in reader.fieldnames if h}
    if "company_name" not in headers or "title" not in headers:
        raise MarketError("CSV/TSV에는 필수 열 'company_name'과 'title'이 포함되어야 합니다.")

    companies: list[dict[str, Any]] = []
    postings: list[dict[str, Any]] = []
    for row_idx, row in enumerate(reader, start=2):
        norm_row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
        cname = norm_row.get("company_name", "")
        title = norm_row.get("title", "")
        if not cname and not title:
            continue
        if not cname or not title:
            raise MarketError(f"CSV {row_idx}행: company_name과 title은 모두 비어 있을 수 없습니다.")
        domain_tags = _split_multi(norm_row.get("domain_tags", ""))
        locations = _split_multi(norm_row.get("locations", ""))
        emp_types = _split_multi(norm_row.get("employment_types", ""))
        companies.append(
            {
                "canonical_name": cname,
                "domain_tags": domain_tags,
                "source_ref": norm_row.get("source_url") or norm_row.get("source_portal") or None,
            }
        )
        conditions: list[dict[str, Any]] = []
        min_y = _parse_optional_float(norm_row.get("min_years", ""), "min_years")
        max_y = _parse_optional_float(norm_row.get("max_years", ""), "max_years")
        if min_y is not None or max_y is not None:
            conditions.append(
                {
                    "id": "csv_exp_years",
                    "label": "경력 연차",
                    "direction": "posting_to_candidate",
                    "modality": "hard_required",
                    "key": "exp:years",
                    "operator": "numeric_range",
                    "params": {"min": min_y, "max": max_y, "require_valid": False},
                    "certainty": "explicit",
                }
            )
        req_text = norm_row.get("requirements_text", "")
        attributes: dict[str, Any] = {}
        if locations:
            attributes["locations"] = locations
        if emp_types:
            attributes["employment_types"] = emp_types
        if domain_tags:
            attributes["domain_tags"] = domain_tags

        posting_rec: dict[str, Any] = {
            "company_name": cname,
            "title": title,
            "source_url": norm_row.get("source_url", ""),
            "source_portal": norm_row.get("source_portal", ""),
            "collected_at": norm_row.get("collected_at") or as_of,
            "deadline": norm_row.get("deadline") or "unknown",
            "attributes": attributes,
            "conditions": conditions,
            "raw_requirements_text": req_text or None,
        }
        if req_text:
            posting_rec["requirements_extracted"] = False
        postings.append(posting_rec)
    return {"schema_version": SCHEMA_VERSION, "companies": companies, "postings": postings}


def ingest_data(
    market_dir: Path,
    raw_text: str,
    *,
    fmt: str = "json",
    as_of: str | None = None,
) -> dict[str, Any]:
    as_of_str = as_of or today_iso()
    parse_iso_date(as_of_str, "as_of")
    store = MarketStore.load(market_dir)

    if fmt == "csv":
        payload = parse_ingest_csv_text(raw_text, as_of_str)
    elif fmt == "json":
        payload = parse_ingest_json_text(raw_text)
    else:
        raise MarketError(f"지원되지 않는 ingest 형식입니다: {fmt!r}")

    companies_added = 0
    companies_merged = 0
    alias_map: dict[str, str] = {}

    raw_companies = payload.get("companies")
    if isinstance(raw_companies, dict):
        comp_list = []
        for k, v in raw_companies.items():
            if not isinstance(v, dict):
                raise MarketError(f"companies[{k}] 항목은 객체여야 합니다.")
            item = dict(v)
            item.setdefault("company_id", k)
            comp_list.append(item)
    elif isinstance(raw_companies, list):
        comp_list = raw_companies
    elif raw_companies is None:
        comp_list = []
    else:
        raise MarketError("ingest JSON의 companies는 리스트 또는 객체여야 합니다.")

    for crec in comp_list:
        orig_cid = crec.get("company_id")
        resolved_cid, created = store.upsert_company(crec, as_of_str)
        if orig_cid:
            alias_map[str(orig_cid).strip()] = resolved_cid
        if created:
            companies_added += 1
        else:
            companies_merged += 1

    postings_added = 0
    postings_merged = 0
    raw_postings = payload.get("postings") or []
    if not isinstance(raw_postings, list):
        raise MarketError("ingest JSON의 postings는 리스트여야 합니다.")
    for prec in raw_postings:
        _, created = store.upsert_posting(prec, as_of_str, company_alias_map=alias_map)
        if created:
            postings_added += 1
        else:
            postings_merged += 1

    snapshots_added = 0
    snapshots_updated = 0
    raw_snapshots = payload.get("snapshots")
    snap_list: list[dict[str, Any]] = []
    if isinstance(raw_snapshots, dict):
        for k, v in raw_snapshots.items():
            if not isinstance(v, list):
                raise MarketError(f"snapshots[{k}] 항목은 리스트여야 합니다.")
            for item in v:
                if not isinstance(item, dict):
                    raise MarketError(f"snapshots[{k}] 내부 항목은 객체여야 합니다.")
                s_item = dict(item)
                s_item.setdefault("company_id", k)
                snap_list.append(s_item)
    elif isinstance(raw_snapshots, list):
        snap_list = raw_snapshots
    elif raw_snapshots is not None:
        raise MarketError("ingest JSON의 snapshots는 리스트 또는 객체여야 합니다.")

    for srec in snap_list:
        created = store.upsert_snapshot(srec, as_of_str, company_alias_map=alias_map)
        if created:
            snapshots_added += 1
        else:
            snapshots_updated += 1

    archived_now = store.archive_expired(as_of_str)
    store.save()
    return {
        "as_of": as_of_str,
        "format": fmt,
        "companies_added": companies_added,
        "companies_merged": companies_merged,
        "postings_added": postings_added,
        "postings_merged": postings_merged,
        "snapshots_added": snapshots_added,
        "snapshots_updated": snapshots_updated,
        "expired_archived": archived_now,
        "totals": {
            "companies": len(store.companies),
            "postings": len(store.postings),
            "snapshots": sum(len(v) for v in store.snapshots.values()),
        },
    }


_STATUS_KO = {
    "collected": "수집됨",
    "no_public_data": "공개자료없음",
    "blocked": "차단",
}


def export_promotion_bundle(
    market_dir: Path,
    company_ids: list[str],
    *,
    as_of: str | None = None,
) -> dict[str, Any]:
    """선택한 회사의 정식 위키 승격용 비-.md(.bundle.txt) 초안 번들을 생성한다."""
    as_of_str = as_of or today_iso()
    parse_iso_date(as_of_str, "as_of")
    store = MarketStore.load(market_dir)
    if not company_ids:
        raise MarketError("export-promotion-bundle에는 하나 이상의 company_id가 필요합니다.")

    bundles: list[dict[str, Any]] = []
    promo_dir = market_dir / "promotions"

    for cid in company_ids:
        validate_company_id(cid)
        if cid not in store.companies:
            raise MarketError(f"존재하지 않는 company_id입니다: {cid!r}")
        comp = store.companies[cid]
        comp_postings = [p for p in store.postings if p.get("company_id") == cid]
        latest = select_latest_snapshots(store.snapshots, cid, as_of_str)

        axis_status_labels = []
        for idx, ax in enumerate(VALID_AXES, start=1):
            snap = latest.get(ax)
            lbl = _STATUS_KO.get(snap["status"], snap["status"]) if snap else "미수집"
            axis_status_labels.append(f"{idx}축({lbl})")

        lines: list[str] = [
            f"# 승격 초안 번들: {comp['canonical_name']} ({cid})",
            f"- 기준일: {as_of_str}",
            f"- 별칭: {', '.join(comp.get('aliases') or [])}",
            f"- 식별자: {json.dumps(comp.get('identifiers') or {}, ensure_ascii=False)}",
            f"- 조사 상태: {' / '.join(axis_status_labels)}",
            "- 안내: 이 파일은 career-record-keeper 정식 적재용 스냅샷 요약 초안입니다(원문 웹페이지 대체 아님).",
            "",
            "## 자사 기재 (채용 포털·공고)",
        ]
        if not comp_postings:
            lines.append("- 등록된 공고 없음")
        else:
            for p in comp_postings:
                urls = ", ".join(p.get("source_urls") or ([p["source_url"]] if p.get("source_url") else []))
                lines.append(
                    f"- [{p['status']}] {p['title']} (수집일: {p['collected_at']}, 마감: {p['deadline']}, 출처: {urls or '없음'})"
                )
                if p.get("notes_text"):
                    lines.append(f"  - 메모: {p['notes_text']}")
                if p.get("raw_requirements_text"):
                    lines.append(f"  - 원문 요건: {p['raw_requirements_text']}")

        axis_titles = {
            "axis1_official": "## 1축: 외부 공식·실물",
            "axis2_metrics": "## 2축: 객관적 회사 평가 지표",
            "axis3_reviews": "## 3축: 직원·커뮤니티·주변 평가",
        }
        for ax in VALID_AXES:
            lines.append("")
            lines.append(axis_titles[ax])
            snap = latest.get(ax)
            if snap is None:
                lines.append(f"- 조사 상태: 미수집 ({as_of_str})")
                continue
            lines.append(
                f"- 기준일: {snap['as_of']} / 상태: {_STATUS_KO.get(snap['status'], snap['status'])} / 식별자 일치: {snap.get('identity_match_count', 0)}건({', '.join(snap.get('matched_identifiers') or []) or '없음'})"
            )
            if snap.get("summary"):
                lines.append(f"- 요약: {snap['summary']}")
            if snap.get("metrics"):
                lines.append(f"- 지표: {json.dumps(snap['metrics'], ensure_ascii=False)}")
            for rf in snap.get("red_flags") or []:
                lines.append(f"- 적신호({rf['category']}): {rf['reason']}")
            for note in snap.get("tradeoff_notes") or []:
                lines.append(f"- 참고·표본 한계: {note}")
            for src in snap.get("sources") or []:
                lines.append(f"- 출처 URL: {src.get('url', '없음')} (시점: {src.get('date', '미상')})")

        out_path = promo_dir / f"{cid}.bundle.txt"
        atomic_write_text(out_path, "\n".join(lines) + "\n")
        bundles.append({"company_id": cid, "bundle_path": str(out_path)})

    return {"as_of": as_of_str, "exported_count": len(bundles), "bundles": bundles}


def link_wiki(
    market_dir: Path,
    company_id: str,
    wiki_ref: str,
    *,
    project_root: Path,
    check_exists: bool = False,
    as_of: str | None = None,
) -> dict[str, Any]:
    """정식 위키 적재 후 companies.json의 wiki_ref를 갱신한다."""
    validate_company_id(company_id)
    resolved_wiki = resolve_project_subpath(
        project_root, "career/things", wiki_ref, require_ext=".md"
    )
    if check_exists and not resolved_wiki.is_file():
        raise MarketError(f"지정한 wiki_ref 파일이 존재하지 않습니다: {wiki_ref}")

    store = MarketStore.load(market_dir)
    if company_id not in store.companies:
        raise MarketError(f"존재하지 않는 company_id입니다: {company_id!r}")

    rel_posix = resolved_wiki.relative_to(project_root.resolve()).as_posix()
    store.companies[company_id]["wiki_ref"] = rel_posix
    store.companies[company_id]["updated_at"] = as_of or today_iso()
    store.save()
    return {"company_id": company_id, "wiki_ref": rel_posix, "updated": True}
