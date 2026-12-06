# job_manager — 커리어를 기록해 두고 꺼내 쓰는 에이전트 하네스

이력서, 증명서, 프로젝트, 채용 공고 같은 자료를 에이전트(Claude Code 또는 Antigravity)에게 건네면, 에이전트가 이 저장소 안의 위키에 정리해 쌓습니다. 취업이나 이직이 필요할 때 매번 처음부터 자신을 다시 설명하지 않아도 되도록 돕는 도구입니다.

- 적힌 내용을 그대로 믿지 않습니다. 자료에서 읽은 내용은 검증 전까지 "기재"로 두고, 다른 자료나 사실과 대조해 확인된 것만 사실(data)로 사용합니다.
- 사실을 지어내지 않습니다. 근거 없는 수치를 추정해 적거나, 공고의 키워드를 이력에 억지로 심거나, 직함을 바꿔 쓰는 것도 모두 날조로 금지합니다.
- 최종 지원서 작성과 제출은 사람이 직접 합니다. 에이전트는 근거와 재료를 정리합니다.

## 1. 시작하기 전에

| 필요한 도구 | 용도 |
|---|---|
| Claude Code 또는 Antigravity | 이 폴더의 스킬과 헌법(`CLAUDE.md` = `AGENTS.md`)을 읽고 작업하는 에이전트 |
| git (Windows는 Git Bash 함께 설치) | 기록 이력 관리 및 개인 기록의 외부 유출을 막는 git 훅 실행 |
| Python 3 | 위키 무결성 검사(`check_records.py`) 및 내장 특수 포맷 해독(`tools/extract_source.py` — `.hwpx`, `.docx`, `.pptx`, `.zip` 2단 중첩 포함, `.mht`/`.mhtml`) 실행 |

**선택 외부 도구(없어도 기본 포맷은 그대로 동작합니다):**

| 도구 | 지원 포맷 | 환경 변수 재정의 | 미설치 시 동작 및 참고 |
|---|---|---|---|
| `rhwp`, `auto-hwp`, 또는 `rhwp-python` | `.hwp`, `.hwpx`(레이아웃 PDF) | `JOB_MANAGER_RHWP`, `JOB_MANAGER_AUTO_HWP` (`rhwp-python`은 모듈 자동 탐지) | `rhwp` PDF 출력은 `--features native-skia` 빌드 필요. Rust 미설치 환경에서는 비공식 PyO3 바인딩 `pip install rhwp-python` 선택 사용 가능. `.hwpx`는 내장 파서 자동 폴백, `.hwp`는 `못 읽은 것` 기록 + 설치/PDF 수동 변환 안내 |
| `photocraft-cli` | `.psd`(레이어 JSON + PNG) | `JOB_MANAGER_PHOTOCRAFT_CLI` | Windows `%PROGRAMFILES%\PhotoCraft\`·macOS 앱 번들 자동 탐지. 미설치 시 `못 읽은 것` 기록 + PNG 수동 내보내기 안내 |
| `wordcraft-cli` 또는 `soffice` (LibreOffice) | 구형 `.doc`(`wordcraft-cli` 1순위 텍스트·PDF, `soffice` 폴백 PDF) | `JOB_MANAGER_WORDCRAFT_CLI`, `JOB_MANAGER_SOFFICE` | Windows `%PROGRAMFILES%\WordCraft\`·LibreOffice·macOS 앱 번들 자동 탐지. 미설치 시 `못 읽은 것` 기록 + `.docx`/`.pdf` 수동 저장 안내 |

외부 도구는 `환경 변수 → PATH → OS 표준 설치 위치(Windows %PROGRAMFILES% PhotoCraft/WordCraft/LibreOffice, macOS 앱 번들, ~/.cargo/bin) / 선택 Python 모듈` 순서로 자동 탐지하며, 현재 기기의 준비 상태는 `python -X utf8 tools/extract_source.py doctor`로 확인할 수 있습니다.

## 2. 처음 설정하기

1. 이 저장소를 복제(clone)하거나 포크(fork)합니다.
2. 내려받은 폴더에서 아래 명령으로 git 훅을 켭니다. Claude Code는 이 폴더를 열 때 자동으로 켜며, 에이전트도 첫 기록 전에 켜져 있는지 확인합니다. 그래도 직접 한 번 실행해 두는 것이 가장 확실합니다.

   ```sh
   git config core.hooksPath .githooks
   ```

3. 그 폴더에서 에이전트를 열고 자료를 건넵니다. 첫 기록을 남기기 전에 에이전트가 개인 브랜치(`personal/<이름>`)를 만들고, 이후 모든 기록은 그 브랜치에만 커밋합니다.

## 3. 자료를 건네는 방법

| 전달 방법 | 사용하는 경우 |
|---|---|
| `originals/`에 넣고 "넣었다"고 알리기 | 위키에 반드시 기록할 확정 원본(이력서, 증명서, 프로젝트, 특강, 공고, 제출한 지원서와 결과) |
| `for-agent/`에 넣고 알리기 | 참고용으로 보여 줄 자료나 기록 여부가 애매한 자료. 에이전트가 읽고 처리 여부를 판단합니다 |
| 에이전트에게 파일을 바로 건네기(경로·첨부) | `originals/`와 `for-agent/` 중 맞는 폴더로 에이전트가 분류해 넣은 뒤 작업을 시작합니다 |

방금 있었던 일(무엇을 해냈다, 막혔다, 평가를 들었다)은 파일 없이 대화로 말하면 됩니다.

## 4. 개인 기록 보관과 유출 방지

| 브랜치 | 포함되는 파일 | 원격 푸시 |
|---|---|---|
| `main` | 하네스 본체(헌법, 스킬, 공용 `tools/`, 훅, README, 빈 폴더) | 가능 |
| `personal/<이름>` | 하네스 본체 + 개인 기록(`career/`, 개인 노하우 팩 `career/knowhow/` 포함) | git 훅이 차단 |

- 원본 파일(`originals/`, `for-agent/`)은 어느 브랜치에도 커밋되지 않고 이 기기에만 남습니다. 백업은 직접 챙겨야 합니다.
- 비공개 교육자료나 출처가 불명확한 작성 가이드는 `career/things/`에 적재한 뒤 ⑥ `build-knowhow-pack`으로 개인 브랜치 전용 `career/knowhow/` 노하우 팩으로 가공해 쓸 수 있습니다. 이 노하우 팩은 `main`에 승격하거나 수동 발췌 복붙하지 않습니다.
- `.githooks/`가 차단하는 작업: `personal/`이 아닌 브랜치에 개인 기록을 커밋하거나 병합하는 일, 개인 브랜치나 기록이 담긴 이력을 원격에 푸시하는 일, 공개 대상 파일에 전화번호·이메일·주민등록번호 형식이 포함되는 일.
- 훅은 켜져 있을 때만 동작합니다. 훅을 끄거나 수정해 생긴 유출은 막지 못합니다.
- 개인 작업 폴더에서는 `personal/<이름>` 브랜치에 머무세요. `main`으로 브랜치를 전환하면 git이 작업 폴더에서 개인 기록을 감춥니다(삭제되는 것은 아니며 개인 브랜치로 돌아오면 다시 나타납니다). 하네스 본체를 고칠 때는 별도의 `main` 워크트리(`git worktree`)에서 수정·커밋한 뒤 개인 브랜치로 당겨오기만 합니다.

훅이 제대로 동작하는지는 임시 테스트 저장소로 시험할 수 있습니다.

```sh
sh .githooks/test_hooks.sh
```

## 5. 스킬

| 구분 | 담당 역할 | 스킬 |
|---|---|---|
| ① | 자료를 위키에 쌓고 점검하기 | `career-record-keeper` |
| ② | 나에 대한 설명(information) 정리, 면담 | `interpret-career-record` |
| ③ | 지원할 곳에 맞춘 글의 재료 준비 | `tailor-application` |
| ④ | 면접·채용 상담 준비 | `prepare-interview` |
| ⑤ | 지원처·제안·진로 비교 및 의사결정 | `weigh-career-options` |
| ⑥ | 비공개·출처불명 자료를 개인 노하우 팩(`career/knowhow/`)으로 가공·갱신 | `build-knowhow-pack` |
| | 커밋 메시지 규칙(전역 스킬 사본) | `commit-changes` |
| | ②의 문장 근거 대조(말마디 대조)에 쓰는 무맥락 리뷰 규약(일부 발췌 사본) | `career-fresh-review` |
| | LLM 위키 패턴의 일반 운영 절차(원문 제외 사본) | `llm-wiki-maintainer` |

스킬은 `.claude/skills/`(Claude Code)와 `.agents/skills/`(Antigravity)에 동일한 사본을 두 벌 유지합니다. 개인 노하우 팩(`career/knowhow/`)이 없어도 ③ `tailor-application`은 기본 공개 규칙만으로 그대로 동작하며, 개인 노하우 팩이 있으면 조건에 맞는 팩 1개만 지연 로드해 물리 2패스(작성 틀 `write.md` → 사후 점검표 `check.md`)로 결합합니다. 외부 웹 검색은 별도 전역 스킬(`collect-sources`)이 없어도 프로젝트 헌법 `### 4.1`과 각 스킬의 자립 규약(개인정보 배제·검색어 사전 승인·탐색 상한·출처 기록)만으로 동작하며, `collect-sources`가 설치된 환경에서는 선택 연계합니다.

## 6. 알려진 한계와 향후 패치 과제

- **Notion 페이지 직접 수집 미포함 (향후 통합 예정)**: Notion 페이지 내용을 수정 없이(읽기 전용) Notion MCP 없이 직접 수집하는 기능은 별도 읽기 전용 수집 스킬이 완성된 뒤 통합할 예정입니다. 그전까지는 Notion에서 `Markdown & CSV`로 내보낸 `.zip`(2단 중첩 `.zip` 포함)·`.md`·`.pdf` 파일을 `originals/`에 넣어 `tools/extract_source.py`로 처리할 수 있습니다.
- **선택 외부 도구 미설치 환경의 바이너리 포맷 제약**: `.hwp`, `.psd`, 구형 `.doc`의 자동 해독은 위 §1의 선택 외부 도구(`rhwp`/`auto-hwp`/`rhwp-python`, `photocraft-cli`, `wordcraft-cli`/`soffice`) 설치를 전제합니다. 무승인 자동 설치는 하지 않으며, 미설치 기기에서는 추측·날조 없이 `못 읽은 것` 기록 후 수동 변환 대안을 안내하거나 사용자 명시 승인 시 설치 후 재추출합니다.
- **이미지 OCR 미내장**: 스캔 이미지나 `.psd` 미리보기 `.png`의 글자 인식은 에이전트 내장 시각 읽기 도구에 맡기며 별도 OCR 엔진을 동봉하지 않습니다.

## 7. 라이선스 · 출처와 크레딧

- **이 저장소의 라이선스는 [Apache License 2.0](LICENSE)입니다.** 복제·포크·수정·재배포 시 `LICENSE` 전문과 제3자 고지([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md))를 함께 유지해야 합니다.
- **이 하네스의 바탕인 "LLM Wiki" 패턴은 Andrej Karpathy의 아이디어입니다.** 원문: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f. `llm-wiki-maintainer`는 그 패턴의 일반 운영 절차와 한국어 해설만 담고 있으며, 원문 전문은 옮기지 않고 링크로만 연결합니다. 원문을 확인·대조한 날짜와 당시 판의 해시는 해당 폴더의 `NOTICE.md`에 있습니다.
- `career-fresh-review`의 규약은 Google의 `elephant-goldfish-model`(Apache License 2.0)을 바탕으로 각색한 문서입니다. 자세한 내용은 해당 폴더의 `NOTICE.md`에 있습니다.
- 커리어·지원 스킬 설계 시 개념과 절차 요소를 참고한 MIT 라이선스 공개 프로젝트 3종(`Paramchoudhary/ResumeSkills`, `poferraz/career-ops`, `varunr89/resume-tailoring-skill`)의 기준 커밋과 `LICENSE` 원문, 그리고 무라이선스 선행 사례(`career-harvest`, 코드·원문 미복제) 표기는 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)에 정리되어 있습니다.
