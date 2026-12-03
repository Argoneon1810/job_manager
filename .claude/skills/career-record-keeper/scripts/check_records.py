r"""커리어 위키의 번호·형식·근거를 검사한다 (career-record-keeper SKILL.md §16).

사용: python -X utf8 check_records.py <기록 뿌리(career)> [--project <프로젝트 뿌리>] [--show-ignored]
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

LINES = {
    'P': '자료 자리 원문 받은_날 누가 누구에게 왜 만든_때 상태 적은_데까지 못_읽은_것',
    'D': '사실 일 종류 때 출처 시선 확인 어긋남 고침 점검',
    'W': '옮긴_글 출처 본_날 언제의_글 시선 갈래 언제까지',
    'I': '글 근거 잇는_방식 다르게_읽힐_수_있는_길 쓴_이 제안을_먼저_봄 말마디_대조 상태',
    'Q': '물음 나온_곳 상태',
}
LINES = {k: [w.replace('_', ' ') for w in v.split()] for k, v in LINES.items()}
VALUES = {
    ('P', '상태'): ['올림', '적는 중', '적음', '대조함', '끝남'],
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
NUM = re.compile(r'\b([PDWIQ]-\d{4})\b')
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
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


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
            elif fingerprint(full) != mark:
                err.append(f'{rel}: 원본이 바뀜: {path}')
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


def check_with_ignored(root, project):
    err, warn, seen = [], [], {}
    text = dict(pages(root))
    for rel, t in text.items():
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
        for num in sorted(set(NUM.findall(t))):
            if num not in seen:
                err.append(f'{rel}: 없는 번호를 가리킴: {num}')
        for link in re.findall(r'\]\(([^)\s]+)\)', t):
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

    for base in ('CLAUDE.md', 'AGENTS.md', '.claude/skills', '.agents/skills', 'docs/concepts', 'tools'):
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
    return err, warn, seen, ignored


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
    a = ap.parse_args(argv)
    if a.fingerprint and a.show_ignored:
        print('--show-ignored는 --fingerprint와 함께 쓸 수 없음')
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
    err, warn, seen, ignored = check_with_ignored(a.root, project)
    for e in err:
        print('[오류]', e)
    for w in warn:
        print('[경고]', w)
    n = {k: sum(x[0] == k for x in seen) for k in 'PDWIQ'}
    suffix = f' (보조 제외 {len(ignored)}건)' if ignored else ''
    print('건수', ' '.join(f'{k} {v}' for k, v in n.items()), f'/ 오류 {len(err)} 경고 {len(warn)}{suffix}')
    if a.show_ignored:
        for p in ignored:
            print(f'[제외] {p}')
    return 1 if err else 0


if __name__ == '__main__':
    sys.exit(main())
