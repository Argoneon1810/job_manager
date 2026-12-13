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
        self.outside = os.path.join(self.tmp.name, 'drop')
        self.project = os.path.join(self.tmp.name, 'project')
        os.makedirs(self.outside)
        os.makedirs(os.path.join(self.project, 'originals'))
        os.makedirs(os.path.join(self.project, 'for-agent'))

    def tearDown(self):
        self.tmp.cleanup()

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
        os.chmod(src, 0o644)


if __name__ == '__main__':
    unittest.main()
