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

P = '# P-0001\n\n- 자료: 말\n- 자리: 대화\n- 원문: raw/a.md\n- 받은 날: 2026-01-01\n- 누가: 본인\n- 누구에게: 에이전트\n- 왜: 모름\n- 만든 때: 모름\n- 작성 티어: 본인 단독 작성\n- 상태: 끝남\n- 적은 데까지: 끝\n- 못 읽은 것: 없음\n'


def p_doc(n, tier='본인 단독 작성', place='대화'):
    tier_line = f'- 작성 티어: {tier}\n' if tier is not None else ''
    return (
        f'# P-{n:04d}\n\n- 자료: 말\n- 자리: {place}\n- 원문: raw/p{n}.md\n'
        f'- 받은 날: 2026-01-01\n- 누가: 본인\n- 누구에게: 에이전트\n- 왜: 모름\n'
        f'- 만든 때: 모름\n{tier_line}- 상태: 끝남\n- 적은 데까지: 끝\n- 못 읽은 것: 없음\n'
    )


def sub_doc(tier='본인 단독 작성', orig='없음', linked='materials.md', body='실제 제출 문안 본문\n'):
    return (
        '# 실제 제출본 스냅샷: 가회사 / 백엔드\n'
        '- 지원할 곳: 가회사 / 백엔드\n'
        '- 제출일: 2026-02-01\n'
        f'- 작성 티어: {tier}\n'
        '- 사용 경계: 상위 위키 역류 및 타사 재사용 금지 — 해당 건 면접·상담 준비 전용\n'
        f'- 제출 문안 원본: {orig}\n'
        f'- 연계 자료: {linked}\n\n'
        '## 제출 문안 원문\n\n'
        f'{body}'
    )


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
        # 원본이 바뀌었는지 대장에 잘못 옮겨 적었는지 가를 수 없으므로 두 지문을 함께 보인다.
        e, _ = self.run_on(self.filed('가'), {'originals/x y.txt': '나'})
        self.assertIn('대장의 지문과 파일의 지문이 다름', e)
        self.assertIn(hashlib.sha256('가'.encode()).hexdigest(), e)
        self.assertIn(hashlib.sha256('나'.encode()).hexdigest(), e)

    def test_original_gone(self):
        self.warn('원본이 사라짐', self.filed('가'))

    def test_raw_with_broken_char_warns_and_does_not_hide_broken_chars(self):
        broken = chr(0xFFFD)
        e, w = self.run_on({'raw/a.md': f'원문 {broken}', 'me/b.md': f'깨짐 {broken}\n'})
        self.assertEqual(e, '')
        self.assertIn('raw/a.md: 원본 텍스트에 깨진 글자(U+FFFD)가 있음', w)
        self.assertIn('me/b.md:1: 다른 문자가 섞임', w)

    def test_unreadable_raw_does_not_stop_the_check(self):
        real = open

        def fake(path, *a, **k):
            if str(path).replace('\\', '/').endswith('raw/bad.md'):
                raise PermissionError('잠김')
            return real(path, *a, **k)

        cr.open = fake
        try:
            e, w = self.run_on({'raw/bad.md': '원문', 'me/b.md': '가상名义\n'})
        finally:
            del cr.open
        self.assertEqual(e, '')
        self.assertIn('raw/bad.md: 원본 텍스트를 읽지 못함(PermissionError)', w)
        self.assertIn('me/b.md:1: 다른 문자가 섞임', w)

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
        self.err('대장의 지문과 파일의 지문이 다름', self.filed('원본', path), {path: '변경'})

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

    def run_cli(self, files, extra=None, args=None):
        with tempfile.TemporaryDirectory() as top:
            base = {'career/sources/P-0001.md': P, 'career/me/a.md': d(1), 'career/things/a.md': W}
            base.update({f'career/{k}': v for k, v in files.items()})
            base.update(extra or {})
            for k, v in base.items():
                p = os.path.join(top, k)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w', encoding='utf-8') as f:
                    f.write(v)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = cr.main([os.path.join(top, 'career')] + (args or []))
            return code, out.getvalue()

    # --- 그룹 1: 작성 티어·기준선·CLI (8건) ---

    def test_tier_all_five_values_allowed(self):
        for idx, tier in enumerate(cr.AUTHORSHIP_TIERS, 2):
            self.ok({f'sources/P-{idx:04d}.md': p_doc(idx, tier=tier)})

    def test_tier_invalid_value_error(self):
        self.err('정해진 값', {'sources/P-0002.md': p_doc(2, tier='AI 생성')})

    def test_tier_missing_without_baseline_and_hint(self):
        code, out = self.run_cli({'sources/P-0001.md': p_doc(1, tier=None), 'sources/P-0002.md': p_doc(2, tier=None)})
        self.assertEqual(code, 1)
        self.assertIn('"작성 티어" 줄이 없거나 비었음', out)
        self.assertIn('- v2_authorship_tier_from: 3', out)

    def test_baseline_unmigrated_ok_and_direct_indirect_k_count(self):
        files = {
            'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: 5\n',
            'sources/P-0001.md': p_doc(1, tier=None),
            'sources/P-0002.md': p_doc(2, tier=None),
            'sources/P-0003.md': p_doc(3, tier=None),
            'sources/P-0004.md': p_doc(4, tier=None),
            'me/a.md': (
                d(1, check='들어맞음 — P-0002, D-0002, W-0001과 견줌')
                + d(2, check='안 함').replace('출처: P-0001', '출처: P-0003')
            ),
            'things/a.md': W.replace('출처: P-0001', '출처: P-0002'),
        }
        code, out = self.run_cli(files)
        self.assertEqual(code, 0)
        self.assertIn('(미이행 구판 4건, 대조 인용 2건)', out)

    def test_show_unmigrated_order_and_with_show_ignored(self):
        files = {
            'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: 4\n',
            'sources/P-0001.md': p_doc(1, tier=None),
            'sources/P-0002.md': p_doc(2, tier=None),
            'sources/P-0003.md': p_doc(3, tier=None),
            'me/a.md': d(1, check='들어맞음 — P-0002과 견줌'),
        }
        extra = {'originals/~$lock.docx': 'lock'}
        code, out = self.run_cli(files, extra=extra, args=['--show-ignored', '--show-unmigrated'])
        self.assertEqual(code, 0)
        idx_ign = out.index('[제외] originals/~$lock.docx')
        idx_pri = out.index('[대조 인용·우선 이행] P-0002 (sources/P-0002.md)')
        idx_rem1 = out.index('[이행 필요] P-0001 (sources/P-0001.md)')
        idx_rem3 = out.index('[이행 필요] P-0003 (sources/P-0003.md)')
        self.assertLess(idx_ign, idx_pri)
        self.assertLess(idx_pri, idx_rem1)
        self.assertLess(idx_rem1, idx_rem3)

    def test_baseline_partial_migration_and_zero_graduation_hint(self):
        files = {
            'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: 3\n',
            'sources/P-0001.md': p_doc(1, tier='본인 단독 작성'),
            'sources/P-0002.md': p_doc(2, tier=None),
            'sources/P-0003.md': p_doc(3, tier=None),
        }
        code, out = self.run_cli(files)
        self.assertEqual(code, 1)
        self.assertIn('P-0003: "작성 티어" 줄이 없거나 비었음', out)
        self.assertIn('(미이행 구판 1건, 대조 인용 0건)', out)

        files['sources/P-0002.md'] = p_doc(2, tier='해당 없음')
        files['sources/P-0003.md'] = p_doc(3, tier='본인 단독 작성')
        code2, out2 = self.run_cli(files, args=['--show-unmigrated'])
        self.assertEqual(code2, 0)
        self.assertNotIn('미이행 구판 0건', out2)
        self.assertIn('[안내] 구판 미이행 0건 — career/schema-baseline.md를 제거하면 전수 v2 엄격 모드로 전환됩니다', out2)
        self.assertIn('[안내] 미이행 구판 없음', out2)

    def test_baseline_malformed_error_and_suppressed_notices(self):
        files = {
            'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: P-0185\n',
            'sources/P-0001.md': p_doc(1, tier=None),
            'sources/P-0002.md': p_doc(2, tier='잘못된티어'),
        }
        code, out = self.run_cli(files, args=['--show-unmigrated'])
        self.assertEqual(code, 1)
        self.assertIn('schema-baseline.md: 기준선 형식이 올바르지 않음', out)
        self.assertIn('P-0002: "작성 티어"의 값이 정해진 값이 아님', out)
        self.assertNotIn('"작성 티어" 줄이 없거나 비었음', out)
        self.assertNotIn('구판 미이행 0건', out)
        self.assertNotIn('[안내] 미이행 구판 없음', out)

    def test_show_unmigrated_with_fingerprint_rejected(self):
        code, _ = self.run_cli({}, args=['--fingerprint', 'originals/', '--show-unmigrated'])
        self.assertEqual(code, 2)

    # --- 그룹 2: 되먹임 오염·우회 차단 (8건) ---

    def test_non_independent_p_sole_verified_error(self):
        for tier in ('AI 보조·본인 작성', 'AI 초안·본인 검토 승인', '모름'):
            self.err(
                '독립 점검 근거로 사용할 수 없음',
                {
                    'sources/P-0002.md': p_doc(2, tier=tier),
                    'me/a.md': d(1, check='증빙됨 — 별도 기록 없음').replace('출처: P-0001', '출처: P-0002'),
                },
            )

    def test_non_independent_p_verified_by_independent_p_ok(self):
        self.ok({
            'sources/P-0002.md': p_doc(2, tier='AI 초안·본인 검토 승인'),
            'me/a.md': d(1, check='증빙됨 — P-0001과 견줌').replace('출처: P-0001', '출처: P-0002'),
        })

    def test_non_independent_p_and_derived_d_cross_check_error_and_mixed_warn(self):
        base_files = {
            'sources/P-0002.md': p_doc(2, tier='AI 보조·본인 작성'),
            'me/a.md': (
                d(1, check='들어맞음 — P-0002과 견줌')
                + d(2, check='안 함').replace('출처: P-0001', '출처: P-0002')
            ),
        }
        self.err('독립 점검 근거로 사용할 수 없음', base_files)
        base_files['me/a.md'] = (
            d(1, check='들어맞음 — D-0002과 견줌')
            + d(2, check='안 함').replace('출처: P-0001', '출처: P-0002')
        )
        self.err('독립 점검 근거로 사용할 수 없음', base_files)
        base_files['me/a.md'] = (
            d(1, check='들어맞음 — W-0001, D-0002과 견줌')
            + d(2, check='안 함').replace('출처: P-0001', '출처: P-0002')
        )
        self.warn('점검 근거에 AI 개입/미확인 출처가 섞여 있음', base_files)

    def test_non_independent_derived_w_blocked_but_external_url_w_allowed(self):
        bad_w = W.replace('출처: P-0001', '출처: P-0002').replace('옮긴 글: 나', '옮긴 글: https://example.com 참고')
        self.err(
            '독립 점검 근거로 사용할 수 없음',
            {'sources/P-0002.md': p_doc(2, tier='AI 보조·본인 작성'), 'things/a.md': bad_w},
        )
        good_w = W.replace('출처: P-0001', '출처: P-0002, https://example.com/official')
        self.ok({'sources/P-0002.md': p_doc(2, tier='AI 보조·본인 작성'), 'things/a.md': good_w})

    def test_info_direct_citation_of_non_independent_w_error(self):
        bad_w = W.replace('출처: P-0001', '출처: P-0002')
        self.err(
            'I 근거로 직접 사용할 수 없음',
            {
                'sources/P-0002.md': p_doc(2, tier='AI 보조·본인 작성'),
                'me/a.md': d(1, check='증빙됨 — P-0001으로 확인'),
                'things/a.md': bad_w,
                'synthesis/a.md': i(base='D-0001, W-0001'),
            },
        )

    def test_new_d_citing_unmigrated_p_or_w_error_and_mixed_warn(self):
        common = {
            'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: 3\n',
            'sources/P-0001.md': p_doc(1, tier=None),
            'sources/P-0002.md': p_doc(2, tier='본인 단독 작성'),
            'sources/P-0003.md': p_doc(3, tier='본인 단독 작성'),
            'things/a.md': W,
        }
        self.err('독립 점검 근거로 사용할 수 없음', {**common, 'me/a.md': d(1, check='들어맞음 — P-0001과 견줌').replace('출처: P-0001', '출처: P-0003')})
        self.err('독립 점검 근거로 사용할 수 없음', {**common, 'me/a.md': d(1, check='들어맞음 — W-0001과 견줌').replace('출처: P-0001', '출처: P-0003')})
        self.warn('점검 근거에 AI 개입/미확인 출처가 섞여 있음', {**common, 'me/a.md': d(1, check='들어맞음 — P-0002, W-0001과 견줌').replace('출처: P-0001', '출처: P-0003')})

    def test_non_independent_migrated_d_citing_unmigrated_p_error(self):
        self.err(
            '독립 점검 근거로 사용할 수 없음',
            {
                'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: 3\n',
                'sources/P-0001.md': p_doc(1, tier=None),
                'sources/P-0002.md': p_doc(2, tier='AI 보조·본인 작성'),
                'me/a.md': d(1, check='들어맞음 — P-0001과 견줌').replace('출처: P-0001', '출처: P-0002'),
            },
        )

    def test_mixed_non_independent_and_unmigrated_source_dw_blocked(self):
        common = {
            'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: 4\n',
            'sources/P-0001.md': p_doc(1, tier='본인 단독 작성'),
            'sources/P-0002.md': p_doc(2, tier='AI 보조·본인 작성'),
            'sources/P-0003.md': p_doc(3, tier=None),
        }
        self.err(
            '독립 점검 근거로 사용할 수 없음',
            {
                **common,
                'me/a.md': (
                    d(1, check='들어맞음 — D-0002과 견줌')
                    + d(2, check='안 함').replace('출처: P-0001', '출처: P-0002, P-0003')
                ),
            },
        )
        self.err(
            'I 근거로 직접 사용할 수 없음',
            {
                **common,
                'me/a.md': d(1, check='증빙됨 — P-0001으로 확인'),
                'things/a.md': W.replace('출처: P-0001', '출처: P-0002, P-0003'),
                'synthesis/a.md': i(base='D-0001, W-0001'),
            },
        )

    # --- 그룹 3: 상위 역류 차단 (4건) ---

    def test_backflow_sources_tailored_error(self):
        self.err('tailored/ 산출물을 상위 계층 근거로', {'sources/P-0001.md': P.replace('자리: 대화', '자리: tailored/a/materials.md')})

    def test_backflow_me_submitted_error(self):
        self.err('tailored/ 산출물을 상위 계층 근거로', {'me/a.md': d(1).replace('출처: P-0001', '출처: P-0001 (submitted.md)')})

    def test_backflow_things_tailored_error(self):
        self.err('tailored/ 산출물을 상위 계층 근거로', {'things/a.md': W.replace('출처: P-0001', '출처: tailored/a/report.md')})

    def test_backflow_synthesis_submitted_error(self):
        self.err('tailored/ 산출물을 상위 계층 근거로', {'synthesis/a.md': i(base='D-0001 (tailored/a/submitted.md)')})

    # --- 그룹 4: submitted.md 스냅샷 검사 (8건) ---

    def test_submitted_headers_and_four_tiers(self):
        for tier in ('본인 단독 작성', 'AI 보조·본인 작성', 'AI 초안·본인 검토 승인', '모름'):
            self.ok({'tailored/co/submitted.md': sub_doc(tier=tier)})
        self.err('정해진 값', {'tailored/co/submitted.md': sub_doc(tier='해당 없음')})
        self.err('"지원할 곳" 머리말', {'tailored/co/submitted.md': sub_doc().replace('- 지원할 곳: 가회사 / 백엔드\n', '')})

    def test_submitted_single_origin_match_mismatch_and_unknown(self):
        self.ok({
            'sources/P-0002.md': p_doc(2, tier='AI 보조·본인 작성'),
            'tailored/co/submitted.md': sub_doc(tier='AI 보조·본인 작성', orig='P-0002'),
        })
        self.ok({
            'sources/P-0002.md': p_doc(2, tier='모름'),
            'tailored/co/submitted.md': sub_doc(tier='모름', orig='P-0002'),
        })
        self.err(
            '최대 개입 작성 티어와 불일치',
            {
                'sources/P-0002.md': p_doc(2, tier='AI 초안·본인 검토 승인'),
                'tailored/co/submitted.md': sub_doc(tier='본인 단독 작성', orig='P-0002'),
            },
        )

    def test_submitted_multi_origin_conservative_max_rank(self):
        files = {
            'sources/P-0002.md': p_doc(2, tier='본인 단독 작성'),
            'sources/P-0003.md': p_doc(3, tier='AI 초안·본인 검토 승인'),
            'tailored/co/submitted.md': sub_doc(tier='AI 초안·본인 검토 승인', orig='P-0002, P-0003'),
        }
        self.ok(files)
        files['tailored/co/submitted.md'] = sub_doc(tier='AI 보조·본인 작성', orig='P-0002, P-0003')
        self.err('최대 개입 작성 티어와 불일치', files)

    def test_submitted_invalid_origin_values_rejected(self):
        self.err('P-번호만 적어야 함', {'tailored/co/submitted.md': sub_doc(orig='이력서.pdf')})
        self.err('P-번호만 적어야 함', {'tailored/co/submitted.md': sub_doc(orig='D-0001')})
        self.err(
            '작성 티어가 비어 있음',
            {
                'schema-baseline.md': '# 스키마 기준선\n- v2_authorship_tier_from: 3\n',
                'sources/P-0002.md': p_doc(2, tier=None),
                'tailored/co/submitted.md': sub_doc(tier='모름', orig='P-0002'),
            },
        )
        self.err(
            '"해당 없음"일 수 없음',
            {
                'sources/P-0002.md': p_doc(2, tier='해당 없음'),
                'tailored/co/submitted.md': sub_doc(tier='본인 단독 작성', orig='P-0002'),
            },
        )

    def test_submitted_linked_materials_non_false_positive_and_missing_p(self):
        self.ok({
            'sources/P-0002.md': p_doc(2, tier='해당 없음'),
            'tailored/co/submitted.md': sub_doc(tier='AI 초안·본인 검토 승인', orig='없음', linked='materials.md, report.md, P-0001, P-0002'),
        })
        self.err('없는 번호', {'tailored/co/submitted.md': sub_doc(linked='materials.md, P-9999')})

    def test_submitted_body_scan_isolation(self):
        body = '### P-2024 과제 요약\n코드 P-1000 및 D-2024를 적용했고 [참고](missing_file.md) 링크가 있음.\n'
        self.ok({'tailored/co/submitted.md': sub_doc(body=body)})

    def test_submitted_missing_body_section_isolated(self):
        broken = (
            '# 실제 제출본 스냅샷: 가회사\n'
            '- 지원할 곳: 가회사\n'
            '- 제출일: 2026-02-01\n'
            '- 작성 티어: 본인 단독 작성\n'
            '- 사용 경계: 면접 전용\n'
            '- 제출 문안 원본: 없음\n'
            '- 연계 자료: materials.md\n\n'
            '본문 안에 P-9999와 [끊김](none.md)이 있어도 구획 누락 오류만 나야 함\n'
        )
        e, _ = self.run_on({'tailored/co/submitted.md': broken})
        self.assertIn('"## 제출 문안 원문" 구획이 없음', e)
        self.assertNotIn('P-9999', e)
        self.assertNotIn('끊긴 링크', e)

    def test_submitted_broken_file_isolation(self):
        e, _ = self.run_on({
            'tailored/bad/submitted.md': '깨진 파일',
            'me/a.md': d(1).replace('- 시선: 본인\n', ''),
        })
        self.assertIn('tailored/bad/submitted.md', e)
        self.assertIn('D-0001: "시선"', e)


if __name__ == '__main__':
    unittest.main()
