r"""copy_handoff.py의 단위 시험. 지어낸 파일로만 한다.

사용: python -X utf8 test_copy_handoff.py
"""
import hashlib
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import copy_handoff as ch  # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest()


class CopyHandoffTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)  # 정리는 나중에 등록한 것부터: 시험 안에서 건 권한 원복이 먼저 돈다
        self.outside = os.path.join(self.tmp.name, 'drop')
        self.project = os.path.join(self.tmp.name, 'project')
        os.makedirs(self.outside)
        os.makedirs(os.path.join(self.project, 'originals'))
        os.makedirs(os.path.join(self.project, 'for-agent'))

    def put(self, name, data, where=None):
        p = os.path.join(where or self.outside, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)
        return p

    def test_byte_exact_copy_keeps_final_newline_and_crlf(self):
        data = '첫 줄\r\n마지막 줄\n'.encode('utf-8')
        src = self.put('요약.txt', data)
        code, lines = ch.copy_in(src, 'originals/2026-12-요약', self.project)
        self.assertEqual(code, 0)
        dest = os.path.join(self.project, 'originals', '2026-12-요약', '요약.txt')
        with open(dest, 'rb') as f:
            self.assertEqual(f.read(), data)
        self.assertEqual(lines[-1], f'- `originals/2026-12-요약/요약.txt` {sha(data)}')

    def test_binary_copy(self):
        data = bytes(range(256)) * 4
        src = self.put('a.pdf', data)
        code, _ = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 0)
        with open(os.path.join(self.project, 'originals', 'a', 'a.pdf'), 'rb') as f:
            self.assertEqual(f.read(), data)

    def test_same_content_already_there_is_reused(self):
        src = self.put('a.txt', b'x\n')
        self.put('a.txt', b'x\n', os.path.join(self.project, 'originals', 'a'))
        code, lines = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 0)
        self.assertIn('이미 있음', lines[0])

    def test_never_overwrites_different_file(self):
        src = self.put('a.txt', b'new\n')
        kept = self.put('a.txt', b'old\n', os.path.join(self.project, 'originals', 'a'))
        code, _ = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 3)
        with open(kept, 'rb') as f:
            self.assertEqual(f.read(), b'old\n')

    def test_for_agent_has_no_ledger_line(self):
        src = self.put('memo.txt', b'm\n')
        code, lines = ch.copy_in(src, 'for-agent', self.project)
        self.assertEqual(code, 0)
        self.assertFalse(any(line.startswith('- `') for line in lines))

    def test_rejects_other_destinations(self):
        src = self.put('a.txt', b'a\n')
        for bad in ('career/raw', '.', '../elsewhere', 'originals/../career', 'originals'):
            code, _ = ch.copy_in(src, bad, self.project)
            self.assertEqual(code, 2, bad)
        self.assertFalse(os.path.exists(os.path.join(self.project, 'career')))

    def test_rejects_file_inside_project_and_missing_file(self):
        inside = self.put('in.txt', b'i\n', self.project)
        self.assertEqual(ch.copy_in(inside, 'originals/in', self.project)[0], 2)
        self.assertEqual(ch.copy_in(os.path.join(self.outside, 'none.txt'), 'originals/x', self.project)[0], 2)
        self.assertEqual(ch.copy_in(self.outside, 'originals/x', self.project)[0], 2)

    def test_mismatch_removes_only_the_new_copy(self):
        src = self.put('a.txt', b'a\n')
        os.chmod(src, 0o444)  # 읽기 전용 원본: copystat이 사본에도 옮긴다
        self.addCleanup(os.chmod, src, 0o644)  # 단언이 실패해도 임시 폴더를 지울 수 있게
        real = ch.fingerprint
        calls = []

        def flaky(path):
            calls.append(path)
            return '0' * 64 if len(calls) == 2 else real(path)

        ch.fingerprint = flaky
        try:
            code, lines = ch.copy_in(src, 'originals/a', self.project)
        finally:
            ch.fingerprint = real
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(os.path.join(self.project, 'originals', 'a', 'a.txt')))
        self.assertTrue(os.path.exists(src))

    def test_rejects_when_not_project_root(self):
        src = self.put('a.txt', b'a\n')
        career = os.path.join(self.project, 'career')
        os.makedirs(career)
        code, _ = ch.copy_in(src, 'originals/a', career)  # career/ 안에서 부른 경우
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(os.path.join(career, 'originals')))

    def test_unreadable_source_creates_nothing(self):
        src = self.put('a.txt', b'a\n')
        real = ch.fingerprint

        def locked(path):
            raise PermissionError('잠김')

        ch.fingerprint = locked
        try:
            code, _ = ch.copy_in(src, 'originals/a', self.project)
        finally:
            ch.fingerprint = real
        self.assertEqual(code, 4)
        self.assertFalse(os.path.exists(os.path.join(self.project, 'originals', 'a')))

    def patched(self, name, value):
        """ch 모듈의 이름 하나를 시험 동안만 바꾼다(open처럼 원래 없던 이름이면 끝나고 지운다)."""
        had = hasattr(ch, name) and name in vars(ch)
        old = getattr(ch, name, None)
        setattr(ch, name, value)
        self.addCleanup(lambda: setattr(ch, name, old) if had else delattr(ch, name))

    def test_source_open_failure_leaves_a_file_created_meanwhile(self):
        # 원본 열기가 실패하는 사이 다른 프로세스가 같은 자리에 파일을 만들었다: 그 파일은 남의 것이다.
        src = self.put('a.txt', b'a\n')
        dest = os.path.join(self.project, 'originals', 'a', 'a.txt')

        def fake_open(path, mode='r', *a, **k):
            if path == src and 'b' in mode:
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                with open(dest, 'wb') as f:
                    f.write(b'theirs\n')
                raise PermissionError('잠김')
            return open(path, mode, *a, **k)

        self.patched('open', fake_open)
        code, lines = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 4)
        self.assertIn('건네받은 파일을 열지 못함', lines[0])
        with open(dest, 'rb') as f:
            self.assertEqual(f.read(), b'theirs\n')

    def test_dest_create_failure_says_so_and_leaves_no_empty_folder(self):
        src = self.put('a.txt', b'a\n')

        def fake_open(path, mode='r', *a, **k):
            if 'x' in mode:
                raise PermissionError('막힘')
            return open(path, mode, *a, **k)

        self.patched('open', fake_open)
        code, lines = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 4)
        self.assertIn('넣을 자리에 파일을 만들지 못함', lines[0])
        self.assertFalse(os.path.exists(os.path.join(self.project, 'originals', 'a')))

    def test_copy_left_behind_is_reported_as_5(self):
        src = self.put('a.txt', b'a\n')
        real = ch.fingerprint
        calls = []

        def second_fails(path):
            calls.append(path)
            if len(calls) == 2:
                raise PermissionError('사본 잠김')
            return real(path)

        def cannot_remove(path):
            raise PermissionError('못 지움')

        self.patched('fingerprint', second_fails)
        self.patched('_remove', cannot_remove)
        code, lines = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 5)
        self.assertIn('검증되지 않은 사본이 남음', lines[0])
        self.assertFalse(any(line.startswith('- `') for line in lines))

    def test_copy_check_failure_removes_the_copy(self):
        src = self.put('a.txt', b'a\n')
        real = ch.fingerprint
        calls = []

        def second_fails(path):
            calls.append(path)
            if len(calls) == 2:
                raise PermissionError('사본 잠김')
            return real(path)

        self.patched('fingerprint', second_fails)
        code, _ = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(os.path.join(self.project, 'originals', 'a', 'a.txt')))

    def test_rejects_differently_cased_drop_folder(self):
        src = self.put('a.txt', b'a\n')
        self.assertEqual(ch.copy_in(src, 'Originals/a', self.project)[0], 2)

    def test_folder_that_is_a_file_is_reported(self):
        src = self.put('a.txt', b'a\n')
        self.put('a', b'not a folder\n', os.path.join(self.project, 'originals'))
        code, _ = ch.copy_in(src, 'originals/a', self.project)
        self.assertEqual(code, 4)
        with open(os.path.join(self.project, 'originals', 'a'), 'rb') as f:
            self.assertEqual(f.read(), b'not a folder\n')

    def test_file_created_meanwhile_is_left_alone(self):
        src = self.put('a.txt', b'a\n')
        dest = os.path.join(self.project, 'originals', 'a', 'a.txt')
        real = os.makedirs

        def racing(path, *a, **k):  # 폴더를 만든 직후 다른 프로세스가 같은 이름의 파일을 만든다
            real(path, *a, **k)
            with open(dest, 'wb') as f:
                f.write(b'theirs\n')

        ch.os.makedirs = racing
        try:
            code, _ = ch.copy_in(src, 'originals/a', self.project)
        finally:
            ch.os.makedirs = real
        self.assertEqual(code, 3)
        with open(dest, 'rb') as f:
            self.assertEqual(f.read(), b'theirs\n')


if __name__ == '__main__':
    unittest.main()
