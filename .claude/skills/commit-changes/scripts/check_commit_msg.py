#!/usr/bin/env python3
r"""커밋 메시지와 유의적 버전(SemVer)·버전 태그를 커밋 전에 검사한다.
글자 수는 바이트가 아니라 글자(코드 포인트)로 센다.

참고 원장: references/commit-and-versioning-sources.md
  - 출처 1: velog.io/@chojs28/Git-커밋-메시지-규칙 (타입(스코프): 주제 + 7대 규칙 + 10개 타입)
  - 출처 2: RomuloOliveira/commit-messages-guide 한국어판 (구체적 제목, 본문 72자, 왜 중심, 단일 언어)
  - 출처 3: Conventional Commits 1.0.0 한국어판 (feat→MINOR, fix→PATCH, !/BREAKING CHANGE→MAJOR)
  - 출처 4: Semantic Versioning 2.0.0 한국어판 (MAJOR.MINOR.PATCH, vX.Y.Z 주석 태그)

쓰는 법:
  python -X utf8 check_commit_msg.py --file <메시지 파일> [--repo <저장소>] [--max-subject 50] [--max-body 72]
  python -X utf8 check_commit_msg.py --repo <저장소> --rev <커밋> [--rev <커밋> ...]
  python -X utf8 check_commit_msg.py --check-tag v0.2.0 [--repo <저장소>]

검사하는 것 (실패하면 끝 코드 1):
  1. 제목이 있고 --max-subject(기본 50) 글자 이내다.
  2. 제목 끝에 마침표(.)가 없다 (출처 1 규칙 4).
  3. 제목이 과거형("~했다", "~했습니다", "~됐다", "Added", "Fixed")이 아니다 (출처 1 규칙 5, 출처 2).
  4. 제목이 맥락 없는 말("수정", "고침", "업데이트", "fix", "update", "wip" 따위)만으로 되어 있지 않다 (출처 2).
  5. '타입(스코프): 주제' 헤더 형식 검사 (출처 1, 출처 3):
     - 타입 접두어가 있으면 허용 타입 10종(feat, fix, build, chore, ci, docs, style, refactor, test, perf)
       소문자인지, 콜론(:) 뒤에 공백과 주제가 있는지 검사한다.
     - --require-type을 주거나, --repo 저장소가 새 저장소(커밋 0개)이거나 최근 커밋 과반수가 타입 헤더를 쓰면
       타입 헤더를 필수로 요구한다(기존 관례가 접두어 없는 문장형인 저장소는 §1.1에 따라 접두어 생략 허용).
  6. 본문이 있으면 제목 뒤에 빈 줄이 하나 있다 (출처 1 규칙 1).
  7. 본문의 각 줄이 --max-body(기본 72) 글자 이내다(트레일러 줄 `Key: value`와 URL만 있는 줄은 뺀다) (출처 1 규칙 6, 출처 2).
  8. --repo를 주면, 제목의 언어(한글 유무)가 그 저장소 최근 커밋 제목 다수와 같다 (출처 2).
  9. --check-tag를 주면 태그 이름이 vMAJOR.MINOR.PATCH 유의적 버전 형식인지 검사한다 (출처 4).

항상 출력하는 것:
  - [SemVer] 이번 커밋의 유의적 버전 영향(MAJOR / MINOR / PATCH / 버전 유지)과,
    --repo에 기존 버전 태그가 있으면 최신 태그 대비 다음 버전 태그 후보(vX.Y.Z).
경고만 하는 것 (끝 코드에 영향 없음):
  - 본문이 없다(왜 바꿨는지를 적을 자리가 없다).
"""
import argparse
import re
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

HANGUL = re.compile(r"[가-힣]")
PAST_END = re.compile(r"([가-힣])(다|습니다|음)\s*[.!]?\s*$")

ALLOWED_TYPES = {
    "feat": "MINOR",
    "fix": "PATCH",
    "perf": "PATCH",
    "build": "NONE",
    "chore": "NONE",
    "ci": "NONE",
    "docs": "NONE",
    "style": "NONE",
    "refactor": "NONE",
    "test": "NONE",
}

HEADER_CANDIDATE = re.compile(r"^([A-Za-z]+)(?:\(([^)]*)\))?(!)?:(.*)$")
BREAKING_LINE = re.compile(r"^BREAKING[ -]CHANGE:\s+\S")


def is_past_ko(subj):
    """끝이 '~ㅆ다', '~ㅆ습니다', '~ㅆ음'이면 과거형이다(했다, 줄였다, 됐다, 했습니다, 했음). 받침 ㅆ = 종성 번호 20."""
    m = PAST_END.search(subj)
    return bool(m) and (ord(m.group(1)) - 0xAC00) % 28 == 20


PAST_EN = re.compile(
    r"^(added|fixed|changed|updated|removed|refactored|implemented|created|deleted|improved)\b",
    re.I,
)
VAGUE = {
    "수정", "고침", "변경", "업데이트", "작업", "정리", "이거 고침", "버그 수정",
    "fix", "fixes", "fixed", "update", "updates", "change", "changes",
    "wip", "misc", "stuff", "minor", "tmp", "test",
}
TRAILER = re.compile(r"^[A-Za-z][A-Za-z0-9-]*: \S")
URL_ONLY = re.compile(r"^\s*(?:[-*]\s*)?<?https?://\S+>?\s*$")
SEMVER_TAG = re.compile(
    r"^(v)?(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)


def git(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if r.returncode != 0:
        raise SystemExit(
            f"git {' '.join(args)} 실패: {r.stderr.decode('utf-8', 'replace').strip()}"
        )
    return r.stdout.decode("utf-8", "replace")


def git_optional(repo, *args):
    r = subprocess.run(["git", "-C", repo, *args], capture_output=True)
    if r.returncode != 0:
        return None
    return r.stdout.decode("utf-8", "replace")


def repo_conventions(repo, n=30):
    """저장소 최근 커밋 n개에서 (다수 언어, 한글 수, 전체 수, 타입 헤더 사용 수)를 읽는다."""
    out = git_optional(repo, "log", f"-{n}", "--format=%s")
    if not out:
        return None, 0, 0, 0
    subs = [s for s in out.splitlines() if s.strip()]
    if not subs:
        return None, 0, 0, 0
    ko = sum(1 for s in subs if HANGUL.search(s))
    typed = 0
    for s in subs:
        m = HEADER_CANDIDATE.match(s.strip())
        if m and m.group(1).lower() in ALLOWED_TYPES:
            typed += 1
    lang = "ko" if ko * 2 >= len(subs) else "other"
    return lang, ko, len(subs), typed


def latest_semver_tag(repo):
    """저장소의 vX.Y.Z 태그 중 가장 높은 정식/프리릴리스 버전을 찾는다."""
    out = git_optional(repo, "tag", "-l")
    if not out:
        return None
    parsed = []
    for raw in out.splitlines():
        t = raw.strip()
        m = SEMVER_TAG.match(t)
        if not m:
            continue
        prefix = m.group(1) or "v"
        maj, min_, pat = int(m.group(2)), int(m.group(3)), int(m.group(4))
        pre = m.group(5) or ""
        # 정식 버전(pre == "")이 같은 숫자의 pre-release보다 우선순위가 높다 (SemVer 2.0.0 §11)
        parsed.append(((maj, min_, pat, 1 if not pre else 0, pre), t, prefix, maj, min_, pat))
    if not parsed:
        return None
    parsed.sort(key=lambda x: x[0])
    _, tag_name, prefix, maj, min_, pat = parsed[-1]
    return tag_name, prefix, maj, min_, pat


def compute_next_tag(latest, bump):
    """(tag_name, prefix, maj, min_, pat)와 bump(MAJOR/MINOR/PATCH)로 다음 태그 후보 문자열을 만든다."""
    if not latest:
        if bump in ("MAJOR", "MINOR", "PATCH"):
            return "태그 없음 → 첫 태그 후보: v0.1.0 (초기 개발) 또는 v1.0.0 (정식 공개 API)"
        return "태그 없음 (이번 커밋은 버전 유지 대상)"
    tag_name, prefix, maj, min_, pat = latest
    if bump == "MAJOR":
        if maj == 0:
            return (
                f"최신 태그 {tag_name} → 다음 태그 후보: {prefix}1.0.0 (정식 공개 전환 시) "
                f"또는 {prefix}0.{min_ + 1}.0 (0.y.z 초기 개발 유지 시)"
            )
        return f"최신 태그 {tag_name} → 다음 태그 후보: {prefix}{maj + 1}.0.0"
    if bump == "MINOR":
        return f"최신 태그 {tag_name} → 다음 태그 후보: {prefix}{maj}.{min_ + 1}.0"
    if bump == "PATCH":
        return f"최신 태그 {tag_name} → 다음 태그 후보: {prefix}{maj}.{min_}.{pat + 1}"
    return f"최신 태그 {tag_name} (이번 커밋은 버전 숫자 유지 대상)"


def parse_header(subj):
    """제목에서 타입(스코프): 주제 헤더를 분석한다.
    반환: (has_header, commit_type, scope, breaking_bang, core_subject, header_errors)
    """
    errs = []
    # 괄호가 열린 채 닫히지 않은 `feat(scope: 제목` 형태도 잡는다
    if re.match(r"^[A-Za-z]+\([^)]*:", subj):
        return True, None, None, False, subj, ["타입 뒤 스코프 괄호 '()'가 닫히지 않았다"]
    m = HEADER_CANDIDATE.match(subj)
    if not m:
        return False, None, None, False, subj, errs

    raw_type, scope, bang, rest = m.group(1), m.group(2), bool(m.group(3)), m.group(4)
    low_type = raw_type.lower()
    allowed_list = ", ".join(ALLOWED_TYPES.keys())

    if raw_type != low_type:
        errs.append(f"커밋 타입은 영문 소문자로 쓴다: '{raw_type}' → '{low_type}'")
    if low_type not in ALLOWED_TYPES:
        errs.append(f"허용되지 않은 커밋 타입이다: '{raw_type}' (허용 10종: {allowed_list})")
    if scope is not None and not scope.strip():
        errs.append("타입 뒤 스코프 괄호 '()'가 비어 있다(스코프가 없으면 괄호를 생략한다)")
    if not rest.startswith(" ") or not rest.strip():
        errs.append("타입 콜론(:) 뒤에는 공백 한 칸과 구체적인 제목이 와야 한다 (예: 'feat: 기능 추가')")

    core = rest.strip() if rest.strip() else subj
    return True, (low_type if low_type in ALLOWED_TYPES else None), scope, bang, core, errs


def classify_semver(commit_type, breaking_bang, body_lines):
    has_breaking_footer = any(BREAKING_LINE.match(l.strip()) for l in body_lines)
    if breaking_bang or has_breaking_footer:
        reason = "'!:' 헤더" if breaking_bang else "'BREAKING CHANGE:' 본문/바닥글"
        return "MAJOR", f"MAJOR ({reason} — 하위 호환성 깨짐)"
    if commit_type == "feat":
        return "MINOR", "MINOR (feat — 하위 호환 새 기능 추가)"
    if commit_type in ("fix", "perf"):
        return "PATCH", f"PATCH ({commit_type} — 하위 호환 버그 수정·성능 개선)"
    if commit_type in ALLOWED_TYPES:
        return "NONE", f"버전 유지 ({commit_type} — 실행 API·기능 변경 없음)"
    return "UNCLASSIFIED", "미분류 (타입 헤더 없음 — 기능 추가면 MINOR, 버그 수정이면 PATCH, 호환성 파괴면 MAJOR)"


def check(msg, max_subject, max_body, lang=None, require_type=False):
    errs, warns = [], []
    lines = msg.replace("\r\n", "\n").rstrip("\n").split("\n")
    lines = [l for l in lines if not l.startswith("#")]
    subj = lines[0].strip() if lines else ""
    if not subj:
        return ["제목이 없다"], warns, ("UNCLASSIFIED", "제목 없음")

    if len(subj) > max_subject:
        errs.append(f"제목이 {len(subj)}자다({max_subject}자 이내)")
    if subj.endswith(".") or subj.endswith("。"):
        errs.append("제목 끝에 마침표(.)를 넣지 않는다 (출처 1 규칙 4)")

    has_header, commit_type, _scope, breaking_bang, core_subj, header_errs = parse_header(subj)
    errs.extend(header_errs)
    if require_type and not has_header:
        allowed_list = ", ".join(ALLOWED_TYPES.keys())
        errs.append(
            f"제목 앞에 '타입(스코프): 주제' 헤더가 없다 (허용 타입 10종: {allowed_list})"
        )

    if is_past_ko(core_subj) or PAST_EN.search(core_subj) or PAST_EN.search(subj):
        errs.append("제목이 과거형이다(명령조나 '~한다', '~함', '~하기'로 쓴다)")

    core_clean = core_subj.strip(" .").lower()
    if core_clean in VAGUE:
        errs.append(f"제목이 맥락 없는 말뿐이다: '{subj}'")

    body = lines[1:]
    body_content_lines = []
    if body:
        if body[0].strip() != "":
            errs.append("제목 다음 줄이 빈 줄이 아니다")
        for i, l in enumerate(body[1:], start=3):
            body_content_lines.append(l)
            if TRAILER.match(l) or BREAKING_LINE.match(l) or URL_ONLY.match(l):
                continue
            if len(l) > max_body:
                errs.append(f"{i}번째 줄이 {len(l)}자다({max_body}자 이내): {l[:40]}…")
        text = [l for l in body[1:] if l.strip() and not TRAILER.match(l)]
        if not text:
            warns.append("본문(무엇과 왜 바꿨는지)이 없다")
    else:
        warns.append("본문(무엇과 왜 바꿨는지)이 없다")

    if lang:
        mine = "ko" if HANGUL.search(core_subj) else "other"
        if mine != lang[0]:
            errs.append(
                f"제목 언어가 저장소 관례와 다르다(최근 {lang[2]}개 중 한국어 {lang[1]}개)"
            )

    semver_info = classify_semver(commit_type, breaking_bang, body_content_lines)
    return errs, warns, semver_info


def check_tag_format(tag_name):
    m = SEMVER_TAG.match(tag_name.strip())
    if not m:
        return [
            f"태그 '{tag_name}'이 유의적 버전 형식(vMAJOR.MINOR.PATCH, 예: v0.1.0, v1.2.3)이 아니다"
        ]
    if not m.group(1):
        return [
            f"태그 '{tag_name}' 앞에 'v' 접두어가 없다 (권장 형식: v{tag_name.strip()})"
        ]
    return []


def main():
    ap = argparse.ArgumentParser(
        description="커밋 메시지와 유의적 버전(SemVer)·태그 형식을 검사한다(글자 수는 글자로 센다)."
    )
    ap.add_argument("--file", help="검사할 메시지 파일(git commit -F에 넘길 파일)")
    ap.add_argument(
        "--repo",
        help="저장소 폴더. 주면 최근 커밋의 언어·타입 헤더 관례 및 최신 SemVer 태그와 견준다",
    )
    ap.add_argument("--rev", action="append", help="이미 만든 커밋(여러 번 지정 가능)")
    ap.add_argument("--check-tag", help="생성할 Git 버전 태그 이름(예: v0.2.0)이 SemVer 형식인지 검사")
    ap.add_argument(
        "--require-type",
        action="store_true",
        help="저장소 기존 관례와 관계없이 '타입(스코프): 주제' 헤더를 강제한다",
    )
    ap.add_argument(
        "--no-require-type",
        action="store_true",
        help="새 저장소여도 '타입(스코프): 주제' 헤더 강제를 끈다",
    )
    ap.add_argument("--max-subject", type=int, default=50)
    ap.add_argument("--max-body", type=int, default=72)
    a = ap.parse_args()

    if not a.file and not a.rev and not a.check_tag:
        ap.error("--file, --rev, --check-tag 가운데 하나는 있어야 한다")

    bad = 0
    latest_tag = latest_semver_tag(a.repo) if a.repo else None

    if a.check_tag:
        tag_errs = check_tag_format(a.check_tag)
        if tag_errs:
            bad += 1
            print(f"[FAIL] tag {a.check_tag}")
            for e in tag_errs:
                print(f"  - {e}")
        else:
            print(f"[PASS] tag {a.check_tag}: 유효한 SemVer 태그 형식")
            if latest_tag:
                print(f"  [SemVer] 현재 저장소 최신 태그: {latest_tag[0]}")

    lang = None
    repo_requires_type = False
    if a.repo:
        l, ko, n, typed = repo_conventions(a.repo)
        if l:
            lang = (l, ko, n)
            # 기존 커밋 과반수가 타입 헤더를 쓰면 타입 헤더를 요구한다
            repo_requires_type = (typed * 2 >= n)
        else:
            # 커밋이 아직 없는 새 저장소는 기본값으로 타입(스코프): 주제를 요구한다
            repo_requires_type = True

    require_type = a.require_type or (repo_requires_type and not a.no_require_type)

    items = []
    if a.file:
        with open(a.file, encoding="utf-8") as fh:
            items.append((a.file, fh.read()))
    for r in a.rev or []:
        if not a.repo:
            ap.error("--rev에는 --repo가 필요하다")
        items.append((r, git(a.repo, "log", "-1", "--format=%B", r)))

    for name, msg in items:
        errs, warns, (bump_code, bump_desc) = check(
            msg, a.max_subject, a.max_body, lang, require_type=require_type
        )
        head = msg.strip().split("\n")[0] if msg.strip() else ""
        if errs:
            bad += 1
            print(f"[FAIL] {name}: {head}")
            for e in errs:
                print(f"  - {e}")
        else:
            print(f"[PASS] {name}: {head}")
        for w in warns:
            print(f"  (경고) {w}")
        next_tag_msg = compute_next_tag(latest_tag, bump_code)
        print(f"  [SemVer] {bump_desc} · {next_tag_msg}")

    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
