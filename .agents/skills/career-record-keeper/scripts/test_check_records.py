r"""check_records.py의 단위 시험. 지어낸 기록으로만 한다.

사용: python -X utf8 test_check_records.py
"""
import contextlib
import hashlib
import io
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_records as cr  # noqa: E402

P = '# P-0001\n\n- 자료: 말\n- 자리: 대화\n- 원문: raw/a.md\n- 받은 날: 2026-01-01\n- 누가: 본인\n- 누구에게: 에이전트\n- 왜: 모름\n- 만든 때: 모름\n- 상태: 끝남\n- 적은 데까지: 끝\n- 못 읽은 것: 없음\n'


def d(n, kind='있었던 일', check='들어맞음 — W-0001과 견줌', clash='없음', when='2026-01'):
    return f'### D-{n:04d}\n- 사실: 가\n- 일: 없음\n- 종류: {kind}\n- 때: {when}\n- 출처: P-0001\n- 시선: 본인\n- 확인: 본인 기재\n- 어긋남: {clash}\n- 고침: 없음\n- 점검: {check}\n\n'


W = '### W-0001\n- 옮긴 글: 나\n- 출처: P-0001\n- 본 날: 2026-01-01\n- 언제의 글: 모름\n- 시선: 결과물\n- 갈래: 없음\n- 언제까지: 없음\n'


def i(base='D-0001', who='에이전트', trace='함 (2026-01-02)', state='맞음 (2026-01-02, P-0001)'):
    return f'### I-0001\n- 글: 다\n- 근거: {base}\n- 잇는 방식: 라\n- 다르게 읽힐 수 있는 길: 마\n- 쓴 이: {who}\n- 제안을 먼저 봄: 아니오\n- 말마디 대조: {trace}\n- 상태: {state}\n'


class T(unittest.TestCase):
    def run_on(self, files, extra=None):
        with tempfile.TemporaryDirectory() as top:
            base = {'career/sources/P-0001.md': P, 'career/me/a.md': d(1), 'career/things/a.md': W}
            base.update({f'career/{k}': v for k, v in files.items()})
            base.update(extra or {})
            for k, v in base.items():
                p = os.path.join(top, k)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(v)
            e, w, _ = cr.check(os.path.join(top, 'career'), top)
            return '\n'.join(e), '\n'.join(w)

    def ok(self, files, extra=None):
        e, w = self.run_on(files, extra)
        self.assertEqual((e, w), ('', ''))

    def err(self, word, files, extra=None):
        self.assertIn(word, self.run_on(files, extra)[0])

    def warn(self, word, files, extra=None):
        e, w = self.run_on(files, extra)
        self.assertIn(word, w)
        self.assertEqual(e, '')

    def test_good(self):
        self.ok({'synthesis/a.md': i()})

    def test_missing_number(self):
        self.err('없는 번호', {'questions.md': '### Q-0001\n- 물음: 가\n- 나온 곳: D-0009\n- 상태: 안 물음\n'})

    def test_duplicate(self):
        self.err('겹침', {'me/b.md': d(1)})

    def test_missing_line(self):
        self.err('"시선" 줄', {'me/a.md': d(1).replace('- 시선: 본인\n', '')})

    def test_bad_value(self):
        self.err('정해진 값', {'me/a.md': d(1).replace('있었던 일', '사실')})

    def test_wrong_layer(self):
        self.err('자리가 아님', {'me/b.md': W.replace('W-0001', 'W-0002')})

    def test_info_basis_not_d(self):
        self.err('D나 W가 아님', {'synthesis/a.md': i('D-0001, P-0001')})

    def test_info_no_basis(self):
        self.err('근거가 없음', {'synthesis/a.md': i('없음')})

    def test_info_only_unchecked(self):
        self.err('점검된 D', {'me/a.md': d(1, '서술', '해당 없음'), 'synthesis/a.md': i()})

    def test_writer_and_trace(self):
        self.err('말마디 대조가 맞지', {'synthesis/a.md': i(trace='해당 없음 (사용자가 쓴 글)')})

    def test_confirm_without_p(self):
        self.err('P번호가 없음', {'synthesis/a.md': i(state='맞음 (2026-01-02)')})

    def test_confirm_without_words(self):
        self.err('원문이 없음', {'sources/P-0001.md': P.replace('raw/a.md', '없음'), 'synthesis/a.md': i()})

    def test_clash_but_confirmed(self):
        self.warn('어긋남이 있는데', {'me/a.md': d(1, clash='D-0002') + d(2, clash='D-0001'), 'synthesis/a.md': i()})

    def test_clash_one_way(self):
        self.warn('가리키지 않음', {'me/a.md': d(1, clash='D-0002') + d(2)})

    def test_check_without_target(self):
        self.err('견주었는지', {'me/a.md': d(1, check='들어맞음')})

    def test_wish_without_date(self):
        self.err('날짜가 없음', {'me/a.md': d(1, '바람', '해당 없음', when='모름')})

    def test_private_outside(self):
        bad = {'CLAUDE.md': '연락처 ' + '010' + '-1234-5678'}
        self.err('개인정보의 꼴', {}, bad)
        self.err('개인정보의 꼴', {}, {'AGENTS.md': 'a' + '@' + 'b.com'})
        self.err('개인정보의 꼴', {}, {'CLAUDE.md': '900101' + '-1234567'})

    def test_private_inside_is_fine(self):
        self.ok({'me/a.md': d(1).replace('사실: 가', '사실: ' + '010' + '-1234-5678')})

    def test_place_missing(self):
        self.warn('파일이 없음', {'sources/P-0001.md': P.replace('자리: 대화', '자리: legacy/x.pdf')})

    def filed(self, words, path='originals/x y.txt'):
        mark = hashlib.sha256(words.encode()).hexdigest()
        return {'sources/P-0001.md': P.replace('자리: 대화', '자리: ' + path) + f'\n## 파일\n\n- `{path}` {mark}\n'}

    def test_original_listed(self):
        self.ok(self.filed('가'), {'originals/x y.txt': '가', 'originals/Thumbs.db': '나', 'originals/.gitkeep': ''})

    def test_original_not_processed(self):
        self.warn('처리하지 않음: originals/새 것/a.txt', {}, {'originals/새 것/a.txt': '가'})

    def test_original_changed(self):
        self.err('원본이 바뀜', self.filed('가'), {'originals/x y.txt': '나'})

    def test_original_gone(self):
        self.warn('원본이 사라짐', self.filed('가'))

    def test_original_without_fingerprint(self):
        self.err('지문이 없음', {'sources/P-0001.md': P.replace('자리: 대화', '자리: originals/x.txt')})

    def test_unfinished(self):
        self.warn('끝나지 않음', {'sources/P-0001.md': P.replace('상태: 끝남', '상태: 적는 중')})

    def test_for_agent_as_basis(self):
        self.err('for-agent/를 근거로', {'sources/P-0001.md': P.replace('자리: 대화', '자리: for-agent/x.txt')})

    def test_legacy_as_basis(self):
        self.err('legacy/를 근거로', {'me/a.md': d(1).replace('출처: P-0001', '출처: P-0001 (legacy/x)')})

    def test_old_places_are_checked(self):
        self.err('겹침', {'data/a.md': d(1)})

    def test_fingerprint_lines(self):
        with tempfile.TemporaryDirectory() as top:
            os.makedirs(os.path.join(top, 'career'))
            os.makedirs(os.path.join(top, 'originals', '가'))
            with open(os.path.join(top, 'originals', '가', 'a.txt'), 'w', encoding='utf-8') as f:
                f.write('가')
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cr.main([os.path.join(top, 'career'), '--fingerprint', 'originals/가/'])
            self.assertEqual(code, 0)
            self.assertEqual(cr.FILE.findall(out.getvalue()), [('originals/가/a.txt', hashlib.sha256('가'.encode()).hexdigest())])

    def test_two_copies(self):
        self.warn('두 벌', {}, {'.claude/skills/x/SKILL.md': '가', '.agents/skills/x/SKILL.md': '나'})

    def test_index_count(self):
        self.err('건수가', {'index.md': '- [a](me/a.md): 무엇 2건\n'})
        self.ok({'index.md': '- [a](me/a.md): 무엇 1건\n- [b](things/a.md): D 0건, W 1건\n'})

    def test_broken_link(self):
        self.err('끊긴 링크', {'index.md': '[x](me/none.md)\n'})

    def test_one_broken_entry(self):
        e, _ = self.run_on({'me/a.md': '### D-0001\n망가짐\n\n' + d(2).replace('- 시선: 본인\n', '')})
        self.assertIn('D-0001', e)
        self.assertIn('D-0002: "시선"', e)

    def test_no_root(self):
        self.assertEqual(cr.main(['/no/such/root']), 2)

    def test_ignore_dirs_and_prefixes(self):
        extra = {
            'originals/vault/.obsidian/plugins/a/main.js': 'x',
            'originals/vault/.obsidian/app.json': '{}',
            'originals/__MACOSX/sub/._a.pdf': 'x',
            'originals/.trash/old.md': 'x',
            'originals/repo/.git/HEAD': 'ref',
            'originals/~$이력서.docx': 'lock',
            'originals/._포트폴리오.pdf': 'meta',
        }
        self.ok({}, extra)

    def test_real_career_files_not_ignored(self):
        for path in (
            'originals/노트.md',
            'originals/이력서.pdf',
            'originals/자기소개서.hwp',
            'originals/포폴.psd',
            'originals/증명서.다운로드',
        ):
            self.warn(f'처리하지 않음: {path}', {}, {path: '내용'})

    def test_registered_ignored_file_still_checked(self):
        path = 'originals/vault/.obsidian/app.json'
        self.ok(self.filed('원본', path), {path: '원본'})
        self.err('원본이 바뀜', self.filed('원본', path), {path: '변경'})

    def test_fingerprint_skips_ignored_files(self):
        with tempfile.TemporaryDirectory() as top:
            os.makedirs(os.path.join(top, 'career'))
            for rel, body in (
                ('originals/볼트/문서.md', '본문'),
                ('originals/볼트/.obsidian/app.json', '{}'),
                ('originals/볼트/~$임시.docx', 'lock'),
            ):
                p = os.path.join(top, rel)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(body)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cr.main([os.path.join(top, 'career'), '--fingerprint', 'originals/볼트/'])
            self.assertEqual(code, 0)
            self.assertEqual(cr.FILE.findall(out.getvalue()), [('originals/볼트/문서.md', hashlib.sha256('본문'.encode()).hexdigest())])

    def test_summary_ignored_count_and_show_ignored(self):
        with tempfile.TemporaryDirectory() as top:
            base = {
                'career/sources/P-0001.md': P,
                'career/me/a.md': d(1),
                'career/things/a.md': W,
                'originals/볼트/.obsidian/a.json': '1',
                'originals/볼트/.obsidian/sub/b.js': '2',
                'originals/~$lock.docx': '3',
            }
            for k, v in base.items():
                p = os.path.join(top, k)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(v)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cr.main([os.path.join(top, 'career'), '--show-ignored'])
            self.assertEqual(code, 0)
            text = out.getvalue()
            self.assertIn('(보조 제외 3건)', text)
            self.assertIn('[제외] originals/볼트/.obsidian/a.json', text)
            self.assertIn('[제외] originals/볼트/.obsidian/sub/b.js', text)
            self.assertIn('[제외] originals/~$lock.docx', text)

    def test_summary_omits_ignored_when_zero(self):
        with tempfile.TemporaryDirectory() as top:
            for k, v in (('career/sources/P-0001.md', P), ('career/me/a.md', d(1)), ('career/things/a.md', W)):
                p = os.path.join(top, k)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(v)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cr.main([os.path.join(top, 'career'), '--show-ignored'])
            self.assertEqual(code, 0)
            self.assertNotIn('보조 제외', out.getvalue())
            self.assertNotIn('[제외]', out.getvalue())

    def test_show_ignored_with_fingerprint_rejected(self):
        with tempfile.TemporaryDirectory() as top:
            os.makedirs(os.path.join(top, 'career'))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cr.main([os.path.join(top, 'career'), '--fingerprint', 'originals/', '--show-ignored'])
            self.assertEqual(code, 2)

    def test_private_in_tools_detected(self):
        self.err('개인정보의 꼴', {}, {'tools/sample.py': 'phone = "' + '010' + '-1234-5678"\n'})
        self.err('개인정보의 꼴', {}, {'tools/sub/a.py': 'mail = "user' + '@' + 'example.com"\n'})
        self.ok({}, {'tools/sub/ok.py': 'mail = "noreply@example.com"\n'})


if __name__ == '__main__':
    unittest.main()
