r"""기록 글에 다른 문자가 섞였는지 찾는다 (career-record-keeper SKILL.md §16, check_records.py가 부른다).

로컬 양자화 모델이나 큰 모델이 한국어 글을 쓰다 다른 언어 조각(名义, nhỏ, 에direct)이나 깨진 글자(U+FFFD)를
섞는 일이 있다. 이 모듈은 그 자리를 줄 번호와 조각으로 알려 주기만 한다. 고치는 일은 에이전트가 한다.

- 잡는 것: 한자·가나, 라틴 확장 문자(악센트 글자, 낱말째), 키릴 문자, U+FFFD,
  한글 바로 뒤에 붙은 영어 낱말(3글자 이상, 전부 소문자. 약어·브랜드 표기는 정상으로 본다).
- 건너뛰는 것: 인라인 코드(`...`)와 URL 안, 닫힌 코드 울타리(``` 또는 ~~~) 안,
  원본 텍스트(career/raw/)에 그대로 있는 두 글자 이상 조각.
- 깨진 글자는 원본 텍스트와 대조하지 않고 늘 낸다(원본 텍스트를 읽다 생긴 깨진 글자가 경고를 끄지 않게).
  한 글자 조각도 원본 대조로 빼지 않는다(원본 어딘가에 같은 한자가 있다는 이유로 섞임이 빠지지 않게).
- 잡지 못하는 것: 한글 안에서 깨진 낱말(미답답, 인쿼리). 에이전트가 다시 읽어 찾아야 한다.
- 남는 빈틈: 원본 텍스트 어디에든 있는 여러 글자 조각(一个 등)은 빠진다.
결과는 경고다. 원본(PDF 등)에 정말 있는 한자 이름, 외국어 고유명사, 한글에 붙은 정상 영어(도구는git)를
막지 않기 위해서다. 원본에 같은 표기가 있는 조각은 고치지 않고 남긴 채 보고한다(SKILL.md §16 11번).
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
HANGUL_LATIN = re.compile(r'(?<=[\uac00-\ud7a3])[a-z]{3,}(?![A-Za-z]|' + _EXT + r')')
# URL은 ')'와 한글에서 멈춘다: [링크](https://ex.com)에서, https://ex.com의名义 처럼 뒤에 붙은 글까지 건너뛰지 않게.
# 남는 빈틈: 괄호가 든 URL(위키백과 문서 이름 등)은 괄호 뒤 부분이 검사된다.
SKIP = re.compile(r'`[^`\n]*`|https?://[^\s)<>가-힣]+')
FENCE = re.compile(r'^\s*(`{3,}|~{3,})(.*)$')
BROKEN = '깨진 글자'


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
    """닫힌 코드 블록(``` 또는 ~~~)의 줄 번호 집합. 닫히지 않은 블록은 건너뛰지 않는다.

    닫는 줄은 여는 줄과 같은 문자가 여는 길이 이상 이어지고 뒤에 다른 글이 없어야 한다(CommonMark).
    그래서 ````md 안의 ```는 닫는 줄이 아니고, ```py처럼 정보 문자열이 붙은 줄도 닫는 줄이 아니다.
    ```x```처럼 한 줄 안에서 닫히는 백틱은 울타리를 열지 않는다.
    """
    skip, start, mark, width = set(), None, None, 0
    for n, line in enumerate(lines, 1):
        m = FENCE.match(line)
        if not m:
            continue
        run, rest = m.group(1), m.group(2)
        if start is None:
            if run[0] == '`' and '`' in rest:
                continue
            start, mark, width = n, run[0], len(run)
        elif run[0] == mark and len(run) >= width and not rest.strip():
            skip.update(range(start, n + 1))
            start = mark = None
    return skip


def scan(text, allowed=''):
    """글 한 편을 훑어 [(줄 번호, [(갈래, 조각), ...])]를 낸다.

    allowed(원본 텍스트)에 그대로 있는 두 글자 이상 조각은 뺀다. 깨진 글자와 한 글자 조각은 빼지 않는다.
    """
    lines = text.split('\n')
    skip = _closed_fences(lines)
    out = []
    for n, line in enumerate(lines, 1):
        if n in skip:
            continue
        frags = [(k, f) for k, f in _fragments(line) if not _from_raw(k, f, allowed)]
        if frags:
            out.append((n, frags))
    return out


def _from_raw(kind, frag, allowed):
    """원본 텍스트에 그대로 있어 섞임으로 보지 않을 조각인가."""
    return bool(allowed) and kind != BROKEN and len(frag) >= 2 and frag in allowed


def warnings(text_by_rel, allowed=''):
    """{기록 뿌리 기준 경로: 글}을 받아 check_records 경고 문장 목록을 낸다."""
    warn = []
    for rel in sorted(text_by_rel):
        for n, frags in scan(text_by_rel[rel], allowed):
            shown = ', '.join(f'"{f}"({k})' for k, f in frags)
            warn.append(f'{rel}:{n}: 다른 문자가 섞임: {shown}')
    return warn
