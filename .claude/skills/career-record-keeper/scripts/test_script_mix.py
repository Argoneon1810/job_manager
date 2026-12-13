r"""script_mix.py와 check_records.py 연동의 단위 시험. 지어낸 글로만 한다.

사용: python -X utf8 test_script_mix.py
"""
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_records as cr  # noqa: E402
import script_mix as sm  # noqa: E402


def frags(text, allowed=''):
    return [f for _, fs in sm.scan(text, allowed) for _, f in fs]


class ScanTest(unittest.TestCase):
    def test_catches_each_kind(self):
        text = (
            '- 누가: 본인 (가상 페르소나名义)\n'
            '코드 리뷰 규모 nhỏ(PR 1건)\n'
            '필수 요건에direct·옮김 연결\n'
            '깨진 \ufffd 글자\n'
            '러시아 Привет 섞임\n'
        )
        self.assertEqual(frags(text), ['名义', 'nhỏ', '요건에direct', '\ufffd', 'Привет'])

    def test_line_numbers(self):
        got = sm.scan('정상 줄\n\n처우 협의에서未知\n')
        self.assertEqual(got, [(3, [('한자·가나', '未知')])])

    def test_normal_korean_with_english_passes(self):
        text = (
            'Git을 활용한 협업, CSV를 읽음, Docker Compose로 띄움, FastAPI 기반, 광주IDC, 스케일업TIPS\n'
            '점수 A+, 3,200개 문서, 2024.03 ~ 2024.08, × 표시\n'
            '- 출처: P-0001 (경력 1)\n'
        )
        self.assertEqual(frags(text), [])

    def test_skips_inline_code_url_and_fence(self):
        text = (
            '경로 `career/名义.md` 참고\n'
            '주소 https://example.com/ỏ 열람\n'
            '```\n'
            '名义 nhỏ\n'
            '```\n'
        )
        self.assertEqual(frags(text), [])

    def test_glued_brand_names_pass(self):
        self.assertEqual(frags('카카오Pay, 네이버Cloud, 토스Bank, 삼성SDS 경험'), [])

    def test_tilde_fence_and_unclosed_fence(self):
        self.assertEqual(frags('~~~\n名义\n~~~\n'), [])
        self.assertEqual(frags('```\n名义 아직 안 닫힘\n'), ['名义'])

    def test_allowed_fragments_from_raw_are_skipped(self):
        text = '- 이름 한자: 金道允\n- 회사: Zürich AG\n- 섞임: 未知\n'
        self.assertEqual(frags(text, allowed='성명 金道允, 근무지 Zürich AG'), ['未知'])

    def test_broken_char_and_single_char_are_never_allowed_by_raw(self):
        broken = chr(0xFFFD)
        # 원본 텍스트에 깨진 글자나 같은 한자 한 글자가 있어도 기록 글의 것은 빠지지 않는다.
        self.assertEqual(frags(f'깨짐 {broken}', allowed=f'원문 {broken}'), [broken])
        self.assertEqual(frags('가상名', allowed='長い名前'), ['名'])
        self.assertEqual(frags('가상名义', allowed='名义 원문'), [])

    def test_url_skip_stops_at_closing_paren(self):
        self.assertEqual(frags('[링크](https://ex.com)에서未知를'), ['未知'])
        self.assertEqual(frags('출처(https://ex.com/a)名义'), ['名义'])
        self.assertEqual(frags('출처 https://ex.com의名义 참고'), ['名义'])
        self.assertEqual(frags('https://ex.com에서direct'), ['에서direct'])

    def test_fence_follows_commonmark_length_and_info(self):
        self.assertEqual(frags('````\n```\n名义\n```\n````\n'), [])        # 긴 울타리 안의 짧은 것은 닫는 줄이 아님
        self.assertEqual(frags('```md\n名义\n```py\n未知\n```\n'), [])     # 정보 문자열이 붙은 줄은 닫는 줄이 아님
        # 한 줄 안의 ```名义```는 인라인 코드라 건너뛰고 울타리도 열지 않는다. 그래서 짝이 어긋나지 않는다.
        self.assertEqual(frags('한 줄 ```名义``` 끝\n```\n코드未知\n```\n본문名义\n'), ['名义'])
        # 줄 머리에서 시작하는 ```名义```: 예전 판정은 이것을 여는 줄로 보아 짝이 어긋났다.
        self.assertEqual(frags('```名义``` 끝\n```\n코드未知\n```\n본문名义\n'), ['名义'])

    def test_glued_word_with_accent_is_reported_once(self):
        self.assertEqual(frags('요건에directé'), ['directé'])

    def test_warning_wording(self):
        warn = sm.warnings({'me/work.md': '줄 하나\n규모 nhỏ와未知\n'})
        self.assertEqual(warn, ['me/work.md:2: 다른 문자가 섞임: "未知"(한자·가나), "nhỏ"(라틴 확장 문자)'])


class CheckRecordsHookTest(unittest.TestCase):
    def run_check(self, files):
        with tempfile.TemporaryDirectory() as tmp:
            root = os.path.join(tmp, 'career')
            for rel, body in files.items():
                p = os.path.join(root, rel)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(body)
            err, warn, _, _, _ = cr.check_full(root, tmp)
            return err, [w for w in warn if '다른 문자가 섞임' in w]

    def test_warns_with_location(self):
        _, warn = self.run_check({'me/notes.md': '# 메모\n\n가상 페르소나名义\n'})
        self.assertEqual(warn, ['me/notes.md:3: 다른 문자가 섞임: "名义"(한자·가나)'])

    def test_raw_text_is_allowed_and_not_scanned(self):
        _, warn = self.run_check({
            'raw/2026-01-01-a.md': '성명: 金道允\n일부러 섞은 原文\n',
            'me/basics.md': '# 기본\n\n- 이름 한자: 金道允\n',
        })
        self.assertEqual(warn, [])

    def test_mix_is_warning_not_error(self):
        err, warn = self.run_check({'me/notes.md': '깨짐 \ufffd\n'})
        self.assertEqual(len(warn), 1)
        self.assertFalse(any('섞임' in e for e in err))


if __name__ == '__main__':
    unittest.main()
