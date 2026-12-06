# 처음 설정과 첫 자료 적재 (`guides/getting-started.md`)

> [← 대문 (`README.md`)](../README.md) · [포맷과 선택 도구](optional-tools.md) · [개인 기록·브랜치 보안](privacy-and-branches.md) · [구조와 스킬](architecture-and-skills.md)

이 문서는 저장소를 처음 내려받은 뒤 첫 자료를 기록하고, 내 대화·열람 선호를 맞추기까지의 실행 순서를 안내합니다.

---

## 1. 시작 전 준비물 확인

| 필요한 도구 | 역할 | 확인 명령 |
|---|---|---|
| 에이전트 (테스트 완료: Claude Code, Google Antigravity) | 이 폴더의 헌법(`CLAUDE.md` = `AGENTS.md`)과 스킬(`.claude/skills/` = `.agents/skills/`)을 읽고 작업하는 에이전트. `AGENTS.md`·`.agents/` 규약을 지원하는 다른 에이전트에서도 동작할 수 있으나 테스트하지 않았으며, 에이전트 전용 라이프사이클 훅(`.claude/settings.json` 등)은 자동 동작하지 않을 수 있음 | 각 도구 설치 확인 |
| git (Windows는 Git Bash 포함 설치) | 개인 기록 이력 관리 및 유출 방지 git 훅 실행 | `git --version` |
| Python 3 | 위키 무결성 검사(`check_records.py`) 및 기본 문서 포맷 해독(`tools/extract_source.py`) | `python --version` |

- 별도 전역 스킬이나 전역 헌법이 없어도 **이 저장소 하나만으로 단독 동작**합니다.
- `.hwp`, `.psd`, 구형 `.doc` 파일이 없다면 별도 외부 도구를 설치하지 않아도 됩니다. 특수 포맷 지원 범위는 [문서 포맷과 선택 외부 도구](optional-tools.md)를 참고하세요.

---

## 2. 저장소 설정 (최초 1회)

1. 이 저장소를 복제(clone)하거나 포크(fork)합니다.
2. 내려받은 저장소 폴더에서 git 훅을 켭니다. Claude Code는 이 폴더를 열 때 자동으로 켜고 에이전트도 첫 기록 전에 확인하지만, 직접 한 번 실행해 두는 것이 가장 확실합니다.

   ```sh
   git config core.hooksPath .githooks
   ```

3. 훅이 정상 동작하는지 임시 테스트 저장소로 확인할 수 있습니다(18개 항목 모두 통과 확인).
   - **macOS / Linux / Git Bash**:
     ```sh
     sh .githooks/test_hooks.sh
     ```
   - **Windows PowerShell**:
     ```powershell
     & "C:\Program Files\Git\bin\bash.exe" .githooks/test_hooks.sh
     ```
4. 이 폴더에서 에이전트(테스트 완료: Claude Code, Google Antigravity)를 엽니다. 첫 기록을 남기기 전에 에이전트가 개인 브랜치(`personal/<이름>`)를 만들고, 이후 모든 개인 기록은 그 브랜치에만 커밋합니다.

---

## 3. 자료 건네는 방법

자료는 한꺼번에 몰아넣기보다 하나씩 차례대로 건네면 누락과 오독을 줄일 수 있습니다.

| 전달 방법 | 언제 쓰나 | 동작 방식 |
|---|---|---|
| `originals/`에 넣고 "넣었다"고 알리기 | 위키에 반드시 남길 확정 원본(이력서, 증명서, 프로젝트, 특강, 공고, 실제 제출한 지원서와 결과) | 에이전트가 원본을 수정하지 않고 끝까지 읽어 `career/`에 기록·커밋합니다 |
| `for-agent/`에 넣고 알리기 | 참고용 자료나 위키에 넣을지 애매한 자료 | 에이전트가 읽고 기록 여부를 판단합니다(확실한 기록 대상이면 `originals/`로 옮겨 처리) |
| 에이전트에게 파일을 바로 건네기(경로·첨부) | 폴더를 고르기 번거로울 때 | 에이전트가 `originals/`와 `for-agent/` 중 맞는 폴더로 먼저 분류해 넣은 뒤 작업합니다 |
| 파일 없이 대화로 말하기 | 방금 있었던 일(성과, 막힌 점, 면접·피드백, 희망 조건) | 에이전트가 발언 원문을 `career/raw/`에 1회 옮겨 적은 뒤 정리합니다 |

- **외부 서비스 전송 고지**: 에이전트가 자료를 읽으면 그 내용이 현재 세션의 모델 제공 서비스로 전송됩니다. 첫 자료를 읽기 전에 에이전트가 이 사실을 한 번 알립니다.
- **원본 백업 주의**: `originals/`와 `for-agent/`의 원본 파일은 어느 git 브랜치에도 커밋되지 않고 이 기기에만 남습니다. 중요한 원본 파일은 별도로 백업해 두세요.

---

## 4. 첫 자료 처리 뒤 이어서 하기

1. **자료 적재 (`career-record-keeper`)**: 첫 자료가 처리되면 `career/sources/`(대장), `career/me/`(나에 관한 기재), `career/things/`(회사·공고 등 외부 사실)에 기록되고 개인 브랜치에 커밋됩니다.
2. **나에 대한 설명 정리 (`interpret-career-record`)**: 기록이 어느 정도 쌓인 뒤 "나에 대해 정리해 줘" 또는 "면담하자"고 하면, 여러 사실(data)을 연결해 특정 회사에 묶이지 않는 사람 설명(information)을 초안으로 만들고 본인 확인을 받습니다.
3. **지원 준비 (`tailor-application` · `prepare-interview` · `weigh-career-options`)**: 확인된 사람 설명과 해당 회사·공고 배경 자료가 모이면, 공고별 매칭 표와 지원서 재료(`materials.md`), 면접 예상 질문, 후보 비교 표를 만듭니다.

---

## 5. 내 대화·열람 선호 맞추기 (`preferences/communication.md`)

에이전트의 보고 길이나 열람 형식(예: 결론 먼저, 한 턴에 한 결정씩, 긴 표 대신 핵심 요약)을 세션이 바뀌어도 유지하고 싶다면 대화 중 원하는 방식을 알려 주세요.

- 커리어 사실(`career/me/`)과 섞이지 않도록 개인 브랜치 전용 **`preferences/communication.md`**에 따로 저장합니다(없거나 비어 있으면 기본값으로 바로 동작하며, 작성은 선택 사항입니다).
- 에이전트가 저장 여부를 먼저 확인한 뒤, git 훅과 `personal/*` 브랜치 안전을 확인하고 단일 파일로 커밋합니다.
- 개인 브랜치 운영과 유출 방지 규칙은 [개인 기록 보관과 유출 방지](privacy-and-branches.md)에서 자세히 볼 수 있습니다.
