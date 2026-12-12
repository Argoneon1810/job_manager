# Third-Party Notices & Credits (`THIRD_PARTY_NOTICES.md`)

이 저장소는 [Apache License 2.0](LICENSE)으로 배포됩니다. 아래에는 이 저장소의 스킬·규약을 설계·작성할 때 참고하거나 각색한 제3자 오픈소스 프로젝트·문서·선행 사례, 그리고 이 저장소가 동봉하지 않는 선택 외부 도구의 출처와 라이선스·활용 범위를 투명하게 정리합니다.

---

## 1. 커리어·지원 스킬 참고 프로젝트 (MIT License 3종)

아래 3개 공개 저장소는 확인 시점(`2026-12-06`) 기준 모두 **MIT License**로 공개되어 있습니다. MIT License가 저작권 및 허가 고지 유지를 조건으로 사용·복제·수정·병합·출판·배포를 폭넓게 허용함에 따라, 해당 허용 범위 안에서 **설계 개념과 절차 요소**를 참고·재구성하여 한국어로 독자 작성했습니다(원문 프롬프트나 소스 코드를 그대로 복제해 동봉하지 않았습니다). 확인 시점의 기준 커밋과 `LICENSE` 원문을 아래에 보존합니다.

### 1.1 `Paramchoudhary/ResumeSkills`
- **Repository**: https://github.com/Paramchoudhary/ResumeSkills
- **Pinned Commit**: `74ae19e7c62b0516d1c298328e5544976c12da5d` (확인일: `2026-12-06`)
- **확인 시점 라이선스 및 활용 범위**: MIT License. 허용 범위 내에서 공고 요구사항 분리, 면접·추천인·제안 비교 절차 요소를 참고·재구성함.
- **참고 영역**: `career-record-keeper` §15 (`job-description-analyzer`), `tailor-application` §14, `prepare-interview` §13, `weigh-career-options` §12

```text
MIT License

Copyright (c) 2026 Resume Skills

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### 1.2 `poferraz/career-ops`
- **Repository**: https://github.com/poferraz/career-ops
- **Pinned Commit**: `c682a846df070d3028420df298d608a9aa1b111f` (확인일: `2026-12-06`)
- **확인 시점 라이선스 및 활용 범위**: MIT License. 허용 범위 내에서 외부 문서 불신·미확인 수치 분리, 요구×증거×빈틈 대조, 면접·진로 의사결정 절차 요소를 참고·재구성함.
- **참고 영역**: `career-record-keeper` §15, `tailor-application` §14, `prepare-interview` §13, `weigh-career-options` §12

```text
MIT License

Copyright (c) 2026 Paulo Ferraz

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

### 1.3 `varunr89/resume-tailoring-skill`
- **Repository**: https://github.com/varunr89/resume-tailoring-skill
- **Pinned Commit**: `9a4a0f20f5983d1b533627b8c5191acd1ca0cd89` (확인일: `2026-12-06`)
- **확인 시점 라이선스 및 활용 범위**: MIT License. 허용 범위 내에서 공고 맞춤 분기 질문 및 다중 공고 준비 절차 요소를 참고·재구성함.
- **참고 영역**: `tailor-application` §14, `prepare-interview` §13

```text
MIT License

Copyright (c) 2025 Varun Ramesh

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

---

## 2. 리뷰 규약 · 위키 패턴 · 무라이선스 선행 사례

### 2.1 Google LLC — `elephant-goldfish-model` (Apache License 2.0)
- **Repository**: https://github.com/google/elephant-goldfish-model
- **Pinned Commit**: `72d06f5` (원문 대조일: `2026-11-15`, 라이선스 재확인일: `2026-12-06`)
- **확인 시점 라이선스 및 활용 범위**: Apache License 2.0. 라이선스 전문 사본 포함(저장소 루트 [`LICENSE`](LICENSE)), 저작권 표시 및 변경 사항 고지 조건(§4)에 따라 `.claude/skills/career-fresh-review/references/fresh-review-protocol.md`(및 `.agents/` 사본)를 한국어로 각색·재구성했습니다. 원본 저장소 루트에 별도 `NOTICE` 파일은 없으며, 상세 출처와 변경 고지는 `.claude/skills/career-fresh-review/NOTICE.md`(및 `.agents/` 사본)에 기재되어 있습니다. 이 프로젝트는 Google LLC의 공식 지원 제품이 아닙니다.

### 2.2 Andrej Karpathy — "LLM Wiki" (`llm-wiki.md`, GitHub gist)
- **URL**: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f
- **확인 시점 라이선스 및 활용 범위**: 확인일(`2026-12-01`·`2026-12-06`) 기준 별도 라이선스 표기 없음. 원문 전문은 이 저장소에 포함하지 않고 링크와 한국어 운영 해설만 제공합니다(상세 대조 이력과 기준 해시는 `.claude/skills/llm-wiki-maintainer/NOTICE.md` 및 `.agents/` 사본 참조).
- **원저자 요청 시 대응**: 원작자가 라이선스 조건을 밝히거나 표기 수정·삭제를 요청하면 즉시 따릅니다.

### 2.3 `mingchengdeng32-wq/career-harvest` (무라이선스 선행 사례)
- **Repository**: https://github.com/mingchengdeng32-wq/career-harvest
- **Pinned Commit**: `a4d62a8a0cc93026786530ed08a5330a8d5a02a9` (확인일: `2026-12-06`)
- **확인 시점 라이선스**: `2026-12-06` 기준 저장소에 `LICENSE` 파일이 존재하지 않습니다(기본 저작권 보유 상태).
- **열람 및 활용 인식·범위**: GitHub 이용약관상 공개 저장소의 열람(view) 허용 범위 안에서 내용을 읽었으며, 저작권 보호 대상인 코드·프롬프트 원문과 구조는 일절 복제하지 않았습니다. `career-record-keeper` §8의 일반 작업 기록 읽기 원칙(도입부뿐 아니라 끝까지 읽기, 작업 단위 묶기, 수치마다 출처 표기, 빈도 단정 금지) 수준에서만 아이디어를 참고해 한국어로 독자 작성했고, `career-record-keeper` §15에 선행 사례로 표기합니다.
- **원저자 요청 시 대응**: 무라이선스 저장소를 열람·참고한 데 대해 원저자가 우려하거나 표기 수정·삭제 등 조치를 원할 경우, 언제든지 즉시 응할 용의가 있습니다.

---

## 3. `commit-changes` 참고 표준 · 가이드 (4종)

`.claude/skills/commit-changes/references/commit-and-versioning-sources.md`(및 `.agents/` 사본)는 아래 4개 공개 표준·가이드를 참고해 커밋 메시지·유의적 버전·태깅 규칙을 한국어로 정리했습니다(원문 전문 미복제).

| 출처 | 원문 주소 | 확인 시점 라이선스 (`2026-12-06`) | 활용 범위 및 비고 |
|---|---|---|---|
| `RomuloOliveira/commit-messages-guide` (한국어판) | https://github.com/RomuloOliveira/commit-messages-guide/blob/master/README_ko-KR.md | **CC BY 4.0** (https://creativecommons.org/licenses/by/4.0/) | 저작자·라이선스 표시 조건에 따라 본문 72자 유래·구체적 제목·단일 언어 원칙을 참고·정리 |
| Conventional Commits 1.0.0 (한국어판) | https://www.conventionalcommits.org/ko/v1.0.0/ | 규약 문서 **CC BY 3.0** (https://creativecommons.org/licenses/by/3.0/) / 웹사이트 저장소 MIT | 저작자·라이선스 표시 조건에 따라 `타입(스코프): 주제` 헤더와 SemVer 대응 규칙을 참고·정리 |
| Semantic Versioning 2.0.0 (한국어판) | https://semver.org/lang/ko/ | **CC BY 4.0** (https://creativecommons.org/licenses/by/4.0/, 일부 번역판 CC BY 3.0 병존) | 저작자·라이선스 표시 조건에 따라 `MAJOR.MINOR.PATCH` 및 `vX.Y.Z` 태깅 기준을 참고·정리 |
| 한국어 Git 커밋 메시지 규칙 정리 글 (`velog.io/@chojs28`, Udacity·Angular·Chris Beams 7원칙 소개) | https://velog.io/@chojs28/Git-%EC%BB%A4%EB%B0%8B-%EB%A9%94%EC%8B%9C%EC%A7%80-%EA%B7%9C%EC%B9%99 | 별도 라이선스 미명시 | 공개 웹 페이지 열람 범위 내에서 보편적인 커밋 메시지 7원칙·10종 타입 관례만 참고해 독자 정리(원문 미복제). 원저자가 표기 수정·삭제를 요청할 경우 언제든지 즉시 응할 용의가 있음 |

---

## 4. 동봉하지 않는 선택 외부 도구 (Optional External Tools)

이 저장소는 아래 7개 외부 도구의 소스 코드·바이너리·패키지를 **동봉·재배포·자동 설치하지 않습니다**. 사용자가 자기 기기에 별도로 설치한 경우에만 `tools/extract_source.py`가 서브프로세스(또는 격리 Python 자식 프로세스)로 선택 호출하며, 미설치 환경에서는 오류 없이 수동 변환 대안을 안내합니다. 사용자가 직접 설치 여부를 판단할 수 있도록 각 도구의 출처와 확인일 기준 라이선스를 안내합니다.

| 도구 | 지원 포맷 | 출처 | 라이선스 | 비고 |
|---|---|---|---|---|
| `rhwp` | `.hwp`, `.hwpx` | https://github.com/edwardkim/rhwp | MIT License (`2026-12-06` 확인) | Rust CLI. PDF 출력 시 `--features native-skia` 빌드 필요 |
| `rhwp-python` | `.hwp`, `.hwpx` | https://github.com/DanMeon/rhwp-python (PyPI: https://pypi.org/project/rhwp-python/) | MIT License (`2026-12-06` 확인) | `edwardkim/rhwp` 기반 **비공식 커뮤니티 PyO3 바인딩** (Rust 미설치 환경용 선택 패키지) |
| `auto-hwp` | `.hwp`, `.hwpx` | https://github.com/kwakseongjae/auto-hwp | Apache License 2.0 (`2026-12-06` 확인) | Rust CLI. 동봉 폰트 등 개별 구성요소 라이선스는 해당 저장소 고지 참조 |
| `photocraft-cli` | `.psd` | https://github.com/storytold/photocraft | MIT OR Apache License 2.0 (`2026-12-06` 확인) | 사전 빌드 CLI 바이너리 |
| `wordcraft-cli` | `.doc` | https://github.com/storytold/wordcraft | MIT OR Apache License 2.0 (`2026-12-06` · `2026-12-12` 확인) | 사전 빌드 CLI 바이너리 |
| `pdfcraft-cli` | `.pdf` | https://github.com/storytold/pdfcraft | MIT OR Apache License 2.0 (`2026-12-12` 확인) | 사전 빌드 CLI 바이너리(`v0.23.2` 기준, 무계정·무텔레메트리). 텍스트 중심 로컬 모델(`dsh` 등)에서 `.pdf` 텍스트·PNG 추출용 선택 도구 |
| `soffice` (LibreOffice) | `.doc` | https://www.libreoffice.org/ | MPL-2.0 (`2026-12-06` 확인, 일부 제3자 컴포넌트 별도 라이선스) | 범용 오피스 스위트 |

---

## 5. 동봉하지 않는 런타임 환경 및 표준 라이브러리 (Python 3 · Git)

이 저장소의 Python 스크립트(`tools/`, `.claude/skills/*/scripts/`, `.agents/skills/*/scripts/`)는 외부 PyPI 패키지 의존성 없이 **Python 3 표준 라이브러리만** 호출합니다. 이 저장소는 Python 런타임·표준 라이브러리·Git 바이너리를 **동봉하거나 재배포하지 않으며**, 사용자가 자기 기기에 별도로 설치한 실행 환경을 호출합니다. 각 실행 환경의 라이선스 적용 관계는 다음과 같습니다.

| 구성요소 | 사용 범위 | 배포 여부 | 적용 라이선스 (`2026-12-06` 확인) | 참고 URL |
|---|---|---|---|---|
| **Python 3 및 표준 라이브러리** | `tools/extract_source.py`, `check_records.py`, `check_commit_msg.py` 실행 (`zipfile`, `xml`, `email`, `html`, `hashlib`, `json`, `subprocess`, `tempfile` 등 표준 모듈) | 미동봉 (사용자 기기 설치본 실행) | **PSF License Version 2** (Python Software Foundation License) 및 표준 라이브러리 내부 제3자 구성요소 라이선스(배포판 구성에 따라 `zlib`, `expat`, `OpenSSL`, `SQLite` 등 개별 라이선스 적용) | https://docs.python.org/3/license.html (및 사용자 기기 Python 설치 경로의 `LICENSE.txt`) |
| **Git** | 개인·공유 브랜치 관리 및 `.githooks/` 실행 | 미동봉 (사용자 기기 설치본 실행) | **GNU General Public License v2.0** (GPL-2.0) | https://git-scm.com/ |
| **DeepSeek Harness (`dsh`, 선택 실험 런타임)** | `integrations/dsh/` 로컬 모델 실험 연동 실행 | 미동봉 (사용자 기기 설치본 실행) | 사용자 설치본의 해당 버전 라이선스 적용 (실험 검증 기준 `0.2.3-alpha.4`) | 사용자 로컬 설치본 참조 |
