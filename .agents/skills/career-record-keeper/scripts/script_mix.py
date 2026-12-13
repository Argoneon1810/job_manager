r"""기록 글에 다른 문자가 섞였는지 찾는다 (career-record-keeper SKILL.md §16, check_records.py가 부른다).

로컬 양자화 모델이나 큰 모델이 한국어 글을 쓰다 다른 언어 조각(名义, nhỏ, 에direct)이나 깨진 글자(U+FFFD)를
섞는 일이 있다. 이 모듈은 그 자리를 줄 번호와 조각으로 알려 주기만 한다. 고치는 일은 에이전트가 한다.

- 잡는 것: 한자·가나, 라틴 확장 문자(악센트 글자, 낱말째), 키릴 문자, U+FFFD,
  한글 바로 뒤에 붙은 영어 낱말(3글자 이상, 전부 소문자. 약어·브랜드 표기는 정상으로 본다).
- 건너뛰는 것: 인라인 코드(`...`)와 URL 안, 원본 텍스트(career/raw/)에 그대로 있는 조각.
- 잡지 못하는 것: 한글 안에서 깨진 낱말(미답답, 인쿼리). 에이전트가 다시 읽어 찾아야 한다.
결과는 경고다. 원본에 정말 있는 한자 이름이나 외국어 고유명사를 막지 않기 위해서다.
"""
import re

_EXT = r'[\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f\u1e00-\u1eff]'
FOREIGN = (
    ('한자·가나', re.compile(r'[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+')),
    ('라틴 확장 문자', re.compile(r'[A-Za-z]*(?:' + _EXT + r')+[A-Za-z]*(?:(?:' + _EXT + r')+[A-Za-z]*)*')),
    ('키릴 문자', re.compile(r'[\u0400-\u04ff]+')),
    ('깨진 글자', re.compile(r'\ufffd+')),
)
# 전부 소문자인 낱말만 잡는다: 광주IDC 같은 약어, 카카오Pay 같은 브랜드는 정상이다.
HANGUL_LATIN = re.compile(r'(?<=[\uac00-\ud7a3])[a-z]{3,}(?![A-Za-z])')
SKIP = re.compile(r'`[^`\n]*`|https?://\S+')


def _fragments(line):
    """한 줄에서 (갈래, 조각) 목록을 낸다. 인라인 코드와 URL 안은 보지 않는다."""
    bare = SKIP.sub(' ', line)
    found = []
    for kind, rx in FOREIGN:
        found += [(kind, m.group()) for m in rx.finditer(bare)]
    for m in HANGUL_LATIN.finditer(bare):
        start = m.start()
        word = re.match(r'[가-힣]*', bare[start - 1::-1]).group()[::-1]
        found.append(('한글에 붙은 영어', word + m.group()))
    return found


def _closed_fences(lines):
    """닫힌 코드 블록(``` 또는 ~~~)의 줄 번호 집합. 닫히지 않은 블록은 건너뛰지 않는다."""
    skip, start, mark = set(), None, None
    for n, line in enumerate(lines, 1):
        head = line.lstrip()[:3]
        if head in ('```', '~~~'):
            if start is None:
                start, mark = n, head
            elif head == mark:
                skip.update(range(start, n + 1))
                start = mark = None
    return skip


def scan(text, allowed=''):
    """글 한 편을 훑어 [(줄 번호, [(갈래, 조각), ...])]를 낸다. allowed에 그대로 있는 조각은 뺀다."""
    lines = text.split('\n')
    skip = _closed_fences(lines)
    out = []
    for n, line in enumerate(lines, 1):
        if n in skip:
            continue
        frags = [(k, f) for k, f in _fragments(line) if not (allowed and f in allowed)]
        if frags:
            out.append((n, frags))
    return out


def warnings(text_by_rel, allowed=''):
    """{기록 뿌리 기준 경로: 글}을 받아 check_records 경고 문장 목록을 낸다."""
    warn = []
    for rel in sorted(text_by_rel):
        for n, frags in scan(text_by_rel[rel], allowed):
            shown = ', '.join(f'"{f}"({k})' for k, f in frags)
            warn.append(f'{rel}:{n}: 다른 문자가 섞임: {shown}')
    return warn
