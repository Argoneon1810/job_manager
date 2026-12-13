r"""프로젝트 밖에서 건네받은 파일 하나를 originals/나 for-agent/ 아래로 바이트 그대로 복사한다 (SKILL.md §12).

사용: python -X utf8 copy_handoff.py <건네받은 파일> <넣을 폴더(originals/<자료 이름> 또는 for-agent)> [--project <프로젝트 뿌리>]
끝 코드: 0 복사함(또는 같은 내용이 이미 있음)
         1 사본을 만들다 실패했거나 사본의 지문이 원본과 달라, 이 실행이 만든 사본을 지움
         2 인자 오류(없는 파일, 프로젝트 안의 파일, 넣을 수 없는 폴더, 프로젝트 뿌리가 아님)
         3 같은 이름의 다른 파일이 있음(덮어쓰지 않음)
         4 건네받은 파일을 읽지 못했거나 넣을 자리를 만들지 못함(만든 것 없음. 출력이 어느 쪽인지 밝힌다)
         5 사본을 확인하거나 지우지 못해 검증되지 않은 사본이 남음(대장에 등록하지 말고 사용자에게 알린다)

- 내용을 읽어서 다시 쓰지 않는다. 그렇게 하면 마지막 줄바꿈이 빠지는 식으로 바이트가 달라지고, 대장의 지문이
  틀린 사본을 원본으로 삼게 된다. 바이너리(.pdf, .docx)는 아예 그렇게 옮길 수 없다.
- 기존 파일을 덮어쓰지 않는다. 같은 이름에 같은 내용이면 그 파일을 쓰라고 알리고, 내용이 다르면 끝 코드 3으로 멈춘다.
- 복사한 뒤 양쪽 SHA-256을 견주고, 다르면 방금 만든 사본만 지운다.
- originals/에 넣었으면 대장 "## 파일"에 적을 지문 줄을 낸다(check_records.py --fingerprint와 같은 꼴).
- 프로젝트 안의 파일은 복사하지 않는다(§12는 이동, mv -n).
"""
import argparse
import os
import shutil
import stat
import sys

from check_records import fingerprint

DROPS = ('originals', 'for-agent')


def _inside(path, top):
    try:
        return os.path.commonpath([os.path.realpath(path), os.path.realpath(top)]) == os.path.realpath(top)
    except ValueError:  # 드라이브가 다름
        return False


def copy_in(src, dest_dir, project):
    """(끝 코드, 알릴 줄 목록)을 낸다."""
    missing = [d for d in DROPS if not os.path.isdir(os.path.join(project, d))]
    if missing:
        return 2, [f'프로젝트 뿌리가 아님({", ".join(m + "/" for m in missing)} 없음): {project} '
                   '(프로젝트 뿌리에서 부르거나 --project로 뿌리를 준다)']
    if not os.path.isfile(src):
        return 2, [f'건네받은 파일이 없거나 파일이 아님: {src} (폴더·저장소는 복사하지 않고 대장의 자리에 적는다, §13)']
    if _inside(src, project):
        return 2, [f'프로젝트 안의 파일임: {src} (복사하지 않고 mv -n으로 이동한다, §12)']
    if os.path.normpath(dest_dir).replace('\\', '/').split('/')[0] not in DROPS:
        # Originals/처럼 대소문자만 다르면 Windows에서는 같은 폴더지만 대장 줄 판정이 어긋난다
        return 2, [f'넣을 폴더는 originals/ 또는 for-agent/로 시작해야 함(대소문자까지 같게): {dest_dir}']
    dest_top = os.path.join(project, dest_dir)
    if not any(_inside(dest_top, os.path.join(project, d)) for d in DROPS):
        return 2, [f'넣을 폴더는 originals/ 또는 for-agent/ 아래여야 함: {dest_dir}']
    if os.path.realpath(dest_top) == os.path.realpath(os.path.join(project, 'originals')):
        return 2, ['originals/에는 자료 이름을 딴 하위 폴더를 준다: originals/<자료 이름> (§12)']
    dest = os.path.join(dest_top, os.path.basename(src))
    rel = os.path.relpath(dest, project).replace('\\', '/')
    try:
        want = fingerprint(src)
    except OSError as e:
        return 4, [f'건네받은 파일을 읽지 못함: {e} (아무것도 만들지 않음)']

    if os.path.exists(dest):
        try:
            same = os.path.isfile(dest) and fingerprint(dest) == want
        except OSError as e:
            return 4, [f'같은 이름의 파일을 읽지 못함: {rel}: {e} (아무것도 만들지 않음)']
        if same:
            return 0, [f'같은 내용의 파일이 이미 있음: {rel} (새로 복사하지 않음)', *_ledger_line(rel, want)]
        return 3, [f'같은 이름의 다른 파일이 있음: {rel} (덮어쓰지 않음. 다른 자료 이름의 폴더를 넣을 폴더로 준다)']

    # 원본을 먼저 연다. 열지 못하면 폴더도 만들지 않은 채 끝난다.
    try:
        fin = open(src, 'rb')
    except OSError as e:
        return 4, [f'건네받은 파일을 열지 못함: {e} (만든 것 없음)']
    with fin:
        made_dir = not os.path.isdir(dest_top)
        try:
            os.makedirs(dest_top, exist_ok=True)
        except OSError as e:
            return 4, [f'넣을 폴더를 만들지 못함: {dest_dir}: {e} (만든 것 없음)']
        try:
            fout = open(dest, 'xb')  # 'x': 그 사이 누가 만들었어도 덮어쓰지 않음
        except FileExistsError:
            return 3, [f'같은 이름의 파일이 그 사이 생김: {rel} (덮어쓰지 않음)']
        except OSError as e:
            _drop_empty_dir(dest_top, made_dir)
            return 4, [f'넣을 자리에 파일을 만들지 못함: {rel}: {e} (만든 것 없음)']
        # 여기부터는 이 실행이 만든 사본이다. 실패하면 이 사본만 지운다.
        try:
            with fout:
                shutil.copyfileobj(fin, fout)
            shutil.copystat(src, dest)
        except OSError as e:
            return _discard(dest, rel, f'복사하지 못함: {e}')
    try:
        got = fingerprint(dest)
    except OSError as e:
        return _discard(dest, rel, f'사본의 지문을 내지 못함: {e}')
    if got != want:
        return _discard(dest, rel, f'사본의 지문이 원본과 다름: 원본 {want}, 사본 {got}')
    return 0, [f'복사함: {rel} (원본과 지문 같음: {want})', *_ledger_line(rel, want)]


def _discard(dest, rel, why):
    """이 실행이 만든 사본을 지우고 (1, 줄)을 낸다. 지우지 못하면 사본이 남았다고 밝히고 (5, 줄)을 낸다."""
    try:
        _remove(dest)
    except OSError as e:
        return 5, [f'{why}. 사본을 지우지 못해 검증되지 않은 사본이 남음: {rel} ({e}). '
                   '이 파일을 대장에 등록하지 말고 사용자에게 알린다']
    return 1, [f'{why} (이 실행이 만든 사본은 지움)']


def _drop_empty_dir(path, made):
    """이 실행이 만든 폴더가 비어 있으면 지운다(남의 것이 들어 있으면 그대로 둔다)."""
    if made:
        try:
            os.rmdir(path)
        except OSError:
            pass


def _remove(path):
    """방금 만든 사본만 지운다. copystat이 옮긴 읽기 전용 표시가 있어도 지운다(Windows)."""
    if os.path.exists(path):
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        os.remove(path)


def _ledger_line(rel, digest):
    return [f'- `{rel}` {digest}'] if rel.startswith('originals/') else []


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    ap = argparse.ArgumentParser(description='건네받은 파일을 originals/나 for-agent/로 바이트 그대로 복사한다')
    ap.add_argument('src', help='건네받은 파일 (프로젝트 밖)')
    ap.add_argument('dest_dir', help='넣을 폴더 (프로젝트 뿌리 기준, 예: originals/2026-12-이력서)')
    ap.add_argument('--project', default='.', help='프로젝트 뿌리 (없으면 지금 폴더)')
    a = ap.parse_args(argv)
    code, lines = copy_in(a.src, a.dest_dir, os.path.abspath(a.project))
    for line in lines:
        print(line)
    return code


if __name__ == '__main__':
    sys.exit(main())
