r"""커리어 위키의 번호·형식·근거를 검사한다 (career-record-keeper SKILL.md §16).

사용: python -X utf8 check_records.py <기록 뿌리(career)> [--project <프로젝트 뿌리>] [--show-ignored] [--show-unmigrated]
      python -X utf8 check_records.py <기록 뿌리> --fingerprint <originals의 파일이나 폴더>   자료 쪽의 "## 파일"에 적을 줄을 낸다
끝 코드: 0 문제없음(경고만 있을 때 포함), 1 오류, 2 인자·형식 오류
문장이 근거에서 나오는가, 자료를 잘못 읽었는가, 그 사람에게 정말 그러한가는 보지 못한다.
"""
import argparse
import filecmp
import hashlib
import os
import re
import sys

import script_mix

LINES = {
    'P': '자료 자리 원문 받은_날 누가 누구에게 왜 만든_때 상태 적은_데까지 못_읽은_것',
    'D': '사실 일 종류 때 출처 시선 확인 어긋남 고침 점검',
    'W': '옮긴_글 출처 본_날 언제의_글 시선 갈래 언제까지',
    'I': '글 근거 잇는_방식 다르게_읽힐_수_있는_길 쓴_이 제안을_먼저_봄 말마디_대조 상태',
    'Q': '물음 나온_곳 상태',
}
LINES = {k: [w.replace('_', ' ') for w in v.split()] for k, v in LINES.items()}
AUTHORSHIP_TIERS = (
    '본인 단독 작성',
    'AI 보조·본인 작성',
    'AI 초안·본인 검토 승인',
    '해당 없음',
    '모름',
)
NON_INDEPENDENT_TIERS = frozenset({
    'AI 보조·본인 작성',
    'AI 초안·본인 검토 승인',
    '모름',
})
SNAPSHOT_TIER_RANK = {
    '본인 단독 작성': 0,
    'AI 보조·본인 작성': 1,
    'AI 초안·본인 검토 승인': 2,
    '모름': 3,
}
SNAPSHOT_REQUIRED_HEADERS = (
    '지원할 곳',
    '제출일',
    '작성 티어',
    '사용 경계',
    '제출 문안 원본',
    '연계 자료',
)
VALUES = {
    ('P', '상태'): ['올림', '적는 중', '적음', '대조함', '끝남'],
    ('P', '작성 티어'): list(AUTHORSHIP_TIERS),
    ('D', '종류'): ['있었던 일', '서술', '자기 설명', '바람', '평가'],
    ('D', '시선'): ['본인', '결과물', '타인'],
    ('W', '시선'): ['본인', '결과물', '타인'],
    ('W', '갈래'): ['회사·직무', '지원 방법', '절차·기한', '없음'],
    ('D', '확인'): ['본인 기재', '결과물로 봄', '증빙 있음', '전해 들음'],
    ('D', '점검'): ['안 함', '증빙됨', '들어맞음', '어긋남', '견줄 것이 없음', '해당 없음'],
    ('I', '쓴 이'): ['에이전트', '사용자'],
    ('I', '상태'): ['초안', '맞음', '고침', '아님', '다시 볼 것'],
    ('I', '말마디 대조'): ['함', '안 함', '해당 없음'],
    ('Q', '상태'): ['안 물음', '물음', '답 받음'],
}
LAYERS = {'P': 'sources', 'D': 'me things', 'W': 'things', 'I': 'synthesis', 'Q': ''}
OPEN = ('D', '점검'), ('I', '상태'), ('I', '말마디 대조'), ('Q', '상태')
NUM = re.compile(r'(?<![A-Za-z0-9_-])([PDWIQ]-\d{4})(?![A-Za-z0-9_])')
URL_RE = re.compile(r'https?://\S+')
SUBMITTED_RE = re.compile(r'^tailored/[^/]+/submitted\.md$')
SUBMITTED_BODY_RE = re.compile(r'^## 제출 문안 원문[ \t]*$', re.M)
ORIG_P_LIST_RE = re.compile(r'^P-\d{4}(?:[\s,·/+;]+P-\d{4})*$')
PRIVATE = re.compile(r'(?<!\d)01[0-9][- ]?\d{3,4}[- ]?\d{4}(?!\d)|(?<!\d)\d{6}-[1-4]\d{6}(?!\d)|[\w.+-]+@[\w-]+\.[a-z]{2,}')


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def pages(root):
    for top, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in ('.git', 'raw'))
        for name in sorted(files):
            p = os.path.join(top, name)
            rel = os.path.relpath(p, root).replace('\\', '/')
            if name.endswith('.md'):
                yield rel, read(p)


FILE = re.compile(r'^- `(originals/[^`\n]+)` ([0-9a-f]{64})$', re.M)
IGNORE_DIRS = ('.obsidian', '__MACOSX', '.trash', '.git')
IGNORE_FILES = ('Thumbs.db', 'desktop.ini', '.DS_Store', '.gitkeep')
IGNORE_PREFIXES = ('~$', '._')
NOISE = IGNORE_FILES


def fingerprint(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):  # 큰 파일도 메모리에 다 올리지 않는다
            h.update(block)
    return h.hexdigest()


def is_ignored_original(rel_from_originals):
    parts = [p for p in rel_from_originals.replace('\\', '/').split('/') if p and p != '.']
    if not parts:
        return False
    if any(part in IGNORE_DIRS for part in parts[:-1]):
        return True
    name = parts[-1]
    return name in IGNORE_FILES or name.startswith(IGNORE_PREFIXES)


def scan_originals(project, start='originals'):
    top = os.path.join(project, start)
    orig_root = os.path.join(project, 'originals')
    found, ignored = [], []
    paths = [top] if os.path.isfile(top) else [os.path.join(a, n) for a, _, fs in os.walk(top) for n in fs]
    for p in paths:
        rel_proj = os.path.relpath(p, project).replace('\\', '/')
        try:
            rel_orig = os.path.relpath(p, orig_root).replace('\\', '/')
            if rel_orig.startswith('../') or rel_orig == '..':
                rel_orig = rel_proj
        except ValueError:
            rel_orig = rel_proj
        if is_ignored_original(rel_orig):
            ignored.append(rel_proj)
        else:
            found.append(rel_proj)
    return sorted(found), sorted(ignored)


def originals(project, start='originals'):
    return scan_originals(project, start)[0]


def check_originals(project, text, seen):
    err, warn, listed = [], [], set()
    for rel, t in text.items():
        for path, mark in FILE.findall(t):
            listed.add(path)
            full = os.path.join(project, path)
            if not os.path.exists(full):
                warn.append(f'{rel}: 원본이 사라짐: {path}')
            else:
                actual = fingerprint(full)
                if actual != mark:
                    # 원본이 바뀐 것인지 대장에 잘못 옮겨 적은 것인지 이 스크립트는 가를 수 없다. 두 값을 함께 보인다.
                    err.append(f'{rel}: 대장의 지문과 파일의 지문이 다름(원본이 바뀌었거나 대장에 잘못 옮겨 적었을 수 있음): '
                               f'{path} (대장 {mark}, 파일 {actual})')
    found, ignored = scan_originals(project)
    for path in found:
        if path not in listed:
            warn.append(f'처리하지 않음: {path}')
    for num, (f, where) in seen.items():
        if num[0] == 'P':
            if f.get('자리', '').startswith('originals/') and not FILE.search(text[where]):
                err.append(f'{num}: 자리가 originals/인데 "## 파일"에 지문이 없음')
            if f.get('상태', '').strip() in ('올림', '적는 중', '적음', '대조함'):
                warn.append(f'{num}: 처리가 끝나지 않음 ({f["상태"].strip()})')
        for line, v in f.items():
            if 'for-agent/' in v:
                err.append(f'{num}: for-agent/를 근거로 가리킴 ("{line}")')
            if 'legacy/' in v and num[0] != 'P':
                err.append(f'{num}: legacy/를 근거로 가리킴 ("{line}")')
    return err, warn, ignored


def entries(rel, text):
    heads = list(re.finditer(r'^#{1,3} ([PDWIQ]-\d{4})\b.*$', text, re.M))
    for n, m in enumerate(heads):
        end = heads[n + 1].start() if n + 1 < len(heads) else len(text)
        body = text[m.end():end]
        other = re.search(r'^#{1,3} ', body, re.M)
        body = body[:other.start()] if other else body
        yield m[1], dict(re.findall(r'^- ([^:\n]{1,20}): ?(.*)$', body, re.M)), rel


def _is_submitted(rel):
    return bool(SUBMITTED_RE.match(rel))


def _submitted_header_slice(content):
    m = SUBMITTED_BODY_RE.search(content)
    if m:
        return content[:m.start()], True
    sub = re.search(r'^## ', content, re.M)
    if sub:
        return content[:sub.start()], False
    out = []
    started = False
    for line in content.split('\n'):
        if re.match(r'^- [^:\n]{1,20}:', line):
            started = True
            out.append(line)
        elif not started:
            out.append(line)
        else:
            break
    return '\n'.join(out), False


def parse_schema_baseline(text):
    if 'schema-baseline.md' not in text:
        return {'present': False, 'valid': False, 'from_num': None, 'error': None}
    raw = text['schema-baseline.md']
    matches = re.findall(r'^- v2_authorship_tier_from:(.*)$', raw, re.M)
    if len(matches) == 1 and re.fullmatch(r'[1-9]\d*', matches[0].strip()):
        return {'present': True, 'valid': True, 'from_num': int(matches[0].strip()), 'error': None}
    return {
        'present': True,
        'valid': False,
        'from_num': None,
        'error': 'schema-baseline.md: 기준선 형식이 올바르지 않음',
    }


def non_independent_sources(seen, baseline):
    tier_bad_p = set()
    unmigrated_p = set()
    new_p = set()
    for num, (f, _where) in seen.items():
        if num[0] != 'P':
            continue
        tier = f.get('작성 티어', '').strip()
        p_int = int(num[2:])
        if baseline['valid']:
            if p_int >= baseline['from_num']:
                new_p.add(num)
            elif not tier:
                unmigrated_p.add(num)
        if tier in NON_INDEPENDENT_TIERS:
            tier_bad_p.add(num)

    eff_bad_p = tier_bad_p | unmigrated_p
    tier_bad_d, tier_bad_w = set(), set()
    eff_bad_d, eff_bad_w = set(), set()
    pure_unmigrated_dw = {}

    for num, (f, _where) in seen.items():
        kind = num[0]
        if kind not in ('D', 'W'):
            continue
        src = f.get('출처', '')
        src_ps = [x for x in NUM.findall(src) if x[0] == 'P']
        if not src_ps:
            continue
        has_ext_url = kind == 'W' and bool(URL_RE.search(src))
        if has_ext_url:
            continue
        if all(p in eff_bad_p for p in src_ps):
            if kind == 'D':
                eff_bad_d.add(num)
            else:
                eff_bad_w.add(num)
            if any(p in tier_bad_p for p in src_ps):
                if kind == 'D':
                    tier_bad_d.add(num)
                else:
                    tier_bad_w.add(num)
            if all(p in unmigrated_p for p in src_ps):
                pure_unmigrated_dw[num] = set(src_ps)

    return {
        'tier_bad_p': tier_bad_p,
        'unmigrated_p': unmigrated_p,
        'new_p': new_p,
        'eff_bad_p': eff_bad_p,
        'tier_bad_d': tier_bad_d,
        'tier_bad_w': tier_bad_w,
        'eff_bad_d': eff_bad_d,
        'eff_bad_w': eff_bad_w,
        'pure_unmigrated_dw': pure_unmigrated_dw,
    }


def check_authorship_tier(seen, baseline, non_indep):
    err, warn = [], []
    if baseline['error']:
        err.append(baseline['error'])

    missing_without_baseline = False
    for num, (f, where) in seen.items():
        if num[0] == 'P':
            tier = f.get('작성 티어', '').strip()
            if not tier:
                if not baseline['present']:
                    err.append(f'{num}: "작성 티어" 줄이 없거나 비었음 ({where})')
                    missing_without_baseline = True
                elif baseline['valid'] and int(num[2:]) >= baseline['from_num']:
                    err.append(f'{num}: "작성 티어" 줄이 없거나 비었음 ({where})')
        if where.split('/')[0] in ('sources', 'me', 'things', 'synthesis'):
            for line in ('자리', '원문', '출처', '근거', '점검'):
                v = f.get(line, '')
                if 'tailored/' in v or 'submitted.md' in v:
                    err.append(f'{num}: tailored/ 산출물을 상위 계층 근거로 가리킴 ("{line}")')

    cited_unmigrated = set()
    tier_bad_p = non_indep['tier_bad_p']
    unmigrated_p = non_indep['unmigrated_p']
    new_p = non_indep['new_p']
    eff_bad_p = non_indep['eff_bad_p']
    tier_bad_d = non_indep['tier_bad_d']
    tier_bad_w = non_indep['tier_bad_w']
    eff_bad_d = non_indep['eff_bad_d']
    eff_bad_w = non_indep['eff_bad_w']
    pure_unmigrated_dw = non_indep['pure_unmigrated_dw']

    for num, (f, _where) in seen.items():
        kind = num[0]
        if kind == 'D':
            c = f.get('점검', '').strip()
            if not re.match(r'(증빙됨|들어맞음)', c):
                continue
            refs = NUM.findall(c)
            ext_urls = URL_RE.findall(c)
            if baseline['valid']:
                for r in refs:
                    if r in unmigrated_p:
                        cited_unmigrated.add(r)
                    elif r in pure_unmigrated_dw:
                        cited_unmigrated.update(pure_unmigrated_dw[r])
            d_src_ps = [x for x in NUM.findall(f.get('출처', '')) if x[0] == 'P']
            d_is_new = baseline['valid'] and any(p in new_p for p in d_src_ps)
            d_is_non_indep = bool(d_src_ps) and any(p in tier_bad_p for p in d_src_ps) and all(p in eff_bad_p for p in d_src_ps)
            use_eff = d_is_new or d_is_non_indep
            bad_p = eff_bad_p if use_eff else tier_bad_p
            bad_d = eff_bad_d if use_eff else tier_bad_d
            bad_w = eff_bad_w if use_eff else tier_bad_w

            indep_cnt = len(ext_urls)
            non_indep_cnt = 0
            for r in refs:
                if r not in seen:
                    continue
                rk = r[0]
                if rk == 'P':
                    if r in bad_p:
                        non_indep_cnt += 1
                    else:
                        indep_cnt += 1
                elif rk == 'D':
                    if r in bad_d:
                        non_indep_cnt += 1
                    else:
                        indep_cnt += 1
                elif rk == 'W':
                    if r in bad_w:
                        non_indep_cnt += 1
                    else:
                        indep_cnt += 1

            if (d_is_non_indep or non_indep_cnt > 0) and indep_cnt == 0:
                err.append(f'{num}: AI 개입/미확인 출처를 독립 점검 근거로 사용할 수 없음')
            elif non_indep_cnt > 0 and indep_cnt > 0:
                warn.append(f'{num}: 점검 근거에 AI 개입/미확인 출처가 섞여 있음(독립 근거만 남길 것)')
        elif kind == 'I':
            for r in NUM.findall(f.get('근거', '')):
                if r in tier_bad_w:
                    err.append(f'{num}: AI 개입/미확인 출처에서 파생된 {r}를 I 근거로 직접 사용할 수 없음')

    unmigrated_list = sorted((p, seen[p][1]) for p in unmigrated_p)
    cited_list = sorted((p, seen[p][1]) for p in cited_unmigrated if p in seen)
    return err, warn, {
        'missing_tier_without_baseline': missing_without_baseline,
        'unmigrated': unmigrated_list,
        'cited_unmigrated': cited_list,
    }


def check_submitted_snapshots(text, seen):
    err = []
    for rel, t in text.items():
        if not _is_submitted(rel):
            continue
        try:
            header_text, has_body = _submitted_header_slice(t)
            if not has_body:
                err.append(f'{rel}: "## 제출 문안 원문" 구획이 없음')
            headers = dict(re.findall(r'^- ([^:\n]{1,20}): ?(.*)$', header_text, re.M))
            for h in SNAPSHOT_REQUIRED_HEADERS:
                if h not in headers or not headers[h].strip():
                    err.append(f'{rel}: "{h}" 머리말이 없거나 비었음')
            tier = headers.get('작성 티어', '').strip()
            if tier and tier not in SNAPSHOT_TIER_RANK:
                err.append(f'{rel}: "작성 티어"의 값이 정해진 값이 아님: {tier[:40]}')
            orig_val = headers.get('제출 문안 원본', '').strip()
            if orig_val and orig_val != '없음':
                if not ORIG_P_LIST_RE.fullmatch(orig_val):
                    err.append(f'{rel}: "제출 문안 원본"은 "없음" 또는 P-번호만 적어야 함: {orig_val[:40]}')
                else:
                    orig_ps = [x for x in NUM.findall(orig_val) if x[0] == 'P']
                    ranks = []
                    all_ok = True
                    for p in orig_ps:
                        if p not in seen:
                            all_ok = False
                            continue
                        p_tier = seen[p][0].get('작성 티어', '').strip()
                        if not p_tier:
                            err.append(f'{rel}: 제출 문안 원본 {p}의 작성 티어가 비어 있음(먼저 확정할 것)')
                            all_ok = False
                        elif p_tier == '해당 없음':
                            err.append(f'{rel}: 제출 문안 원본 {p}의 작성 티어가 "해당 없음"일 수 없음')
                            all_ok = False
                        elif p_tier not in SNAPSHOT_TIER_RANK:
                            all_ok = False
                        else:
                            ranks.append(SNAPSHOT_TIER_RANK[p_tier])
                    if all_ok and ranks and tier in SNAPSHOT_TIER_RANK:
                        if SNAPSHOT_TIER_RANK[tier] != max(ranks):
                            err.append(f'{rel}: 제출 문안 원본({", ".join(orig_ps)})의 최대 개입 작성 티어와 불일치')
        except Exception as e:  # 한 파일이 망가져도 나머지를 본다
            err.append(f'{rel}: 읽을 수 없음 ({e})')
    return err


def check_full(root, project):
    err, warn, seen = [], [], {}
    text = dict(pages(root))
    for rel, t in text.items():
        if _is_submitted(rel):
            continue
        for num, f, where in entries(rel, t):
            if num in seen:
                err.append(f'{num}: 번호가 겹침 ({seen[num][1]}, {where})')
                continue
            seen[num] = (f, where)
            try:
                kind = num[0]
                if LAYERS[kind] and where.split('/')[0] not in LAYERS[kind].split():
                    err.append(f'{num}: 있을 자리가 아님 ({where})')
                for line in LINES[kind]:
                    if line not in f or not f[line].strip():
                        err.append(f'{num}: "{line}" 줄이 없거나 비었음 ({where})')
                for (k, line), ok in VALUES.items():
                    v = f.get(line, '').strip()
                    if k == kind and v and not (any(v.startswith(x) for x in ok) if (k, line) in OPEN else v in ok):
                        err.append(f'{num}: "{line}"의 값이 정해진 값이 아님: {v[:40]}')
            except Exception as e:  # 한 건이 망가져도 나머지를 본다
                err.append(f'{num}: 읽을 수 없음 ({e})')

    for rel, t in text.items():
        scan_t = _submitted_header_slice(t)[0] if _is_submitted(rel) else t
        for num in sorted(set(NUM.findall(scan_t))):
            if num not in seen:
                err.append(f'{rel}: 없는 번호를 가리킴: {num}')
        for link in re.findall(r'\]\(([^)\s]+)\)', scan_t):
            if not re.match(r'[a-z]+:', link) and not os.path.exists(os.path.join(root, os.path.dirname(rel), link.split('#')[0])):
                err.append(f'{rel}: 끊긴 링크: {link}')

    for num, (f, where) in seen.items():
        kind = num[0]
        if kind == 'D':
            c = f.get('점검', '')
            if f.get('종류') == '있었던 일' and c.startswith('해당 없음'):
                err.append(f'{num}: 있었던 일인데 점검이 "해당 없음"')
            if f.get('종류') != '있었던 일' and c and not c.startswith('해당 없음'):
                err.append(f'{num}: 있었던 일이 아닌데 점검이 "해당 없음"이 아님')
            if re.match(r'(증빙됨|들어맞음)', c) and len(c) < 8:
                err.append(f'{num}: 점검이 무엇과 견주었는지 없음')
            if f.get('종류') == '바람' and not re.search(r'\d{4}', f.get('때', '')):
                err.append(f'{num}: 바람에 날짜가 없음')
            for o in NUM.findall(f.get('어긋남', '')):
                if o in seen and num not in seen[o][0].get('어긋남', ''):
                    warn.append(f'{num}: {o}의 어긋남 줄이 이 건을 가리키지 않음')
        if kind == 'I':
            base = NUM.findall(f.get('근거', ''))
            if not base:
                err.append(f'{num}: 근거가 없음')
            if any(b[0] not in 'DW' for b in base):
                err.append(f'{num}: 근거가 D나 W가 아님')
            ds = [seen[b][0] for b in base if b in seen and b[0] == 'D']
            who, trace, st = f.get('쓴 이', ''), f.get('말마디 대조', ''), f.get('상태', '')
            if who == '에이전트' and not any(re.match(r'(증빙됨|들어맞음)', d.get('점검', '')) for d in ds):
                err.append(f'{num}: 점검된 D가 근거에 하나도 없음')
            if (who == '사용자') != trace.startswith('해당 없음'):
                err.append(f'{num}: 쓴 이와 말마디 대조가 맞지 않음')
            if re.match(r'(맞음|고침|아님)', st):
                ps = [x for x in NUM.findall(st) if x[0] == 'P']
                if not ps:
                    err.append(f'{num}: 확인에 P번호가 없음')
                for p in ps:
                    if p in seen and seen[p][0].get('원문', '').strip() in ('', '없음'):
                        err.append(f'{num}: 확인이 가리킨 {p}에 원문이 없음')
            if st.startswith('맞음') and any(d.get('어긋남', '없음').strip() != '없음' for d in ds):
                warn.append(f'{num}: 근거에 어긋남이 있는데 "맞음"')
        if kind == 'P':
            for path in re.findall(r'(?:originals|legacy)/.*?(?:(?:\.\w{2,4})+(?![\w.])|/(?=[ ,.]|$))', f.get('자리', '')):
                path = path.strip().rstrip('/')
                if not os.path.exists(os.path.join(project, path)):
                    warn.append(f'{num}: 자리에 파일이 없음: {path}')

    e, w, ignored = check_originals(project, text, seen)
    err, warn = err + e, warn + w

    baseline = parse_schema_baseline(text)
    non_indep = non_independent_sources(seen, baseline)
    te, tw, tier_meta = check_authorship_tier(seen, baseline, non_indep)
    se = check_submitted_snapshots(text, seen)
    err, warn = err + te + se, warn + tw

    raw_top = os.path.join(root, 'raw')
    raw_parts = []
    for a, _, fs in os.walk(raw_top):
        for n in sorted(fs):
            if n.endswith(('.md', '.txt', '.json', '.csv', '.tsv')):
                p = os.path.join(a, n)
                raw_rel = os.path.relpath(p, root).replace('\\', '/')
                try:
                    with open(p, encoding='utf-8', errors='replace') as f:
                        part = f.read()
                except OSError as e:  # 끊긴 링크·잠긴 파일 하나로 검사 전체를 멈추지 않는다
                    warn.append(f'{raw_rel}: 원본 텍스트를 읽지 못함({e.__class__.__name__}): 섞임 검사의 원본 대조에서 뺌')
                    continue
                if chr(0xFFFD) in part:
                    warn.append(f'{raw_rel}: 원본 텍스트에 깨진 글자(U+FFFD)가 있음(UTF-8이 아니거나 옮겨 적을 때 깨짐)')
                raw_parts.append(part)
    raw_text = '\n'.join(raw_parts)
    mix_scope = {rel: (_submitted_header_slice(t)[0] if _is_submitted(rel) else t) for rel, t in text.items()}
    warn += script_mix.warnings(mix_scope, raw_text)

    for line in text.get('index.md', '').split('\n'):
        for path, rest in re.findall(r'\]\(((?:me|things)/[^)]+\.md)\)([^\[]*)', line):
            have = {k: len(re.findall(rf'^### {k}-\d{{4}}', text.get(path, ''), re.M)) for k in 'DW'}
            said = re.findall(r'(?:([DW]) )?(\d+)건', rest)
            total = {k: int(n) for k, n in said if k} or ({'': int(said[0][1])} if said else {})
            for k, n in total.items():
                real = have[k] if k else sum(have.values())
                if real != n:
                    err.append(f'index.md: {path}의 건수가 {n}이라는데 {real}')
        if line.startswith('- [') and 'me/' in line and '건' not in line:
            warn.append(f'index.md: 건수가 없는 줄: {line[:40]}')

    for base in ('CLAUDE.md', 'AGENTS.md', 'CHANGELOG.md', 'guides', '.claude/skills', '.agents/skills', 'docs/specs', 'docs/backlog', 'tools'):
        top = os.path.join(project, base)
        files = [top] if os.path.isfile(top) else [
            os.path.join(a, n) for a, _, b in os.walk(top) if '__pycache__' not in a
            for n in b if n.endswith(('.md', '.py'))
        ]
        for p in files:
            for n, line in enumerate(read(p).split('\n'), 1):
                if 'noreply@' not in line and 'grep -' not in line and 'check-private: skip' not in line and PRIVATE.search(line):
                    err.append(f'{os.path.relpath(p, project)}:{n}: 밖에 개인정보의 꼴이 있음')

    a, b = (os.path.join(project, d, 'skills') for d in ('.claude', '.agents'))
    if os.path.isdir(a) and os.path.isdir(b):
        def tree(top):
            return {os.path.relpath(os.path.join(x, n), top) for x, _, fs in os.walk(top) for n in fs if '__pycache__' not in x}
        ta, tb = tree(a), tree(b)
        for rel in sorted(ta | tb):
            if rel not in ta or rel not in tb or not filecmp.cmp(os.path.join(a, rel), os.path.join(b, rel), shallow=False):
                warn.append(f'두 벌의 스킬이 다름: {rel}')
    meta = {'baseline': baseline, **tier_meta}
    return err, warn, seen, ignored, meta


def check_with_ignored(root, project):
    return check_full(root, project)[:4]


def check(root, project):
    return check_with_ignored(root, project)[:3]


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='커리어 위키의 번호·형식·근거를 검사한다')
    ap.add_argument('root', help='기록 뿌리 (career)')
    ap.add_argument('--project', help='프로젝트 뿌리 (없으면 기록 뿌리의 위)')
    ap.add_argument('--fingerprint', metavar='경로', help='originals의 파일이나 폴더 (프로젝트 뿌리 기준)')
    ap.add_argument('--show-ignored', action='store_true', help='제외된 보조 메타파일 경로를 요약 줄 아래에 출력한다')
    ap.add_argument('--show-unmigrated', action='store_true', help='구판 기준선 미만 미이행 P 목록을 대조 인용 우선으로 출력한다')
    a = ap.parse_args(argv)
    if a.fingerprint and (a.show_ignored or a.show_unmigrated):
        print('--show-ignored/--show-unmigrated는 --fingerprint와 함께 쓸 수 없음')
        return 2
    if not os.path.isdir(a.root):
        print(f'기록 뿌리가 없음: {a.root}')
        return 2
    project = a.project or os.path.dirname(os.path.abspath(a.root))
    if a.fingerprint:
        found = originals(project, a.fingerprint.rstrip('/\\'))
        for p in found:
            print(f'- `{p}` {fingerprint(os.path.join(project, p))}')
        return 0 if found else 2
    err, warn, seen, ignored, meta = check_full(a.root, project)
    for e in err:
        print('[오류]', e)
    for w in warn:
        print('[경고]', w)
    n = {k: sum(x[0] == k for x in seen) for k in 'PDWIQ'}
    bl = meta['baseline']
    unmigrated = meta['unmigrated']
    cited = meta['cited_unmigrated']
    suffix = f' (보조 제외 {len(ignored)}건)' if ignored else ''
    if bl['valid'] and unmigrated:
        suffix += f' (미이행 구판 {len(unmigrated)}건, 대조 인용 {len(cited)}건)'
    print('건수', ' '.join(f'{k} {v}' for k, v in n.items()), f'/ 오류 {len(err)} 경고 {len(warn)}{suffix}')
    if bl['valid'] and not unmigrated:
        print('[안내] 구판 미이행 0건 — career/schema-baseline.md를 제거하면 전수 v2 엄격 모드로 전환됩니다')
    if not bl['present'] and meta['missing_tier_without_baseline']:
        max_p = max((int(x[2:]) for x in seen if x[0] == 'P'), default=0)
        print(f'[안내] 기존 위키에 구판 P가 있다면 career/schema-baseline.md에 "- v2_authorship_tier_from: {max_p + 1}"을 두어 구판 공존 모드로 전환할 수 있습니다')
    if a.show_ignored:
        for p in ignored:
            print(f'[제외] {p}')
    if a.show_unmigrated:
        if bl['present'] and not bl['valid']:
            pass
        elif not bl['valid'] or not unmigrated:
            print('[안내] 미이행 구판 없음')
        else:
            cited_set = {p for p, _ in cited}
            for p_num, rel in cited:
                print(f'[대조 인용·우선 이행] {p_num} ({rel})')
            for p_num, rel in unmigrated:
                if p_num not in cited_set:
                    print(f'[이행 필요] {p_num} ({rel})')
    return 1 if err else 0


if __name__ == '__main__':
    sys.exit(main())
