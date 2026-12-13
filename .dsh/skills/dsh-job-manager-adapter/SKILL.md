---
name: dsh-job-manager-adapter
description: "DeepSeek Harness(순정 dsh) 및 Strata 앱(내장 dsh 계열) 위에서 로컬 모델로 job_manager 커리어 위키를 실행할 때 도구·훅·PDF 해독·서브에이전트·개인정보 경계·128K 컨텍스트 규율을 번역·강제하는 dsh 계열 전용 적응 스킬이다. dsh나 Strata 앱에서 이 프로젝트(job_manager) 세션을 시작하거나 커리어 기록 적재·사람 설명 작성·지원서 맞춤·면접 준비·후보 비교 작업을 수행하기 직전에 담당 도메인 스킬과 함께 가장 먼저 스스로 읽는다. (Korean triggers: 로컬 모델, 딥시크 하네스, dsh, Strata, 하네스 적응, 커리어 작업 시작)"
---

# DeepSeek Harness × job_manager 적응 규칙 (`dsh-job-manager-adapter`)

> **이 스킬은 `job_manager` 프로젝트 헌법(`AGENTS.md`)과 도메인 스킬을 대체하지 않는다.**
> 권위 순서는 `프로젝트 헌법(AGENTS.md) > 공개 도메인 스킬 > 이 적응 스킬`이며, 충돌하면 프로젝트 헌법과 도메인 스킬의 안전장치가 우선한다.
>
> **검증 범위 · 품질 · 취약성 · 격리 고지**
> - 이 적응 스킬은 아래 두 조합에서만 실측 검증되었다:
>   1. **순정 DeepSeek Harness `0.2.3-alpha.4` + `Qwen 3.8 Flash Next 120B (IQ3-XXS)`** (로컬 릴레이 · 128K 컨텍스트 튜닝 · 동반 패치 `integrations/dsh/`, Windows)
>   2. **Strata 앱(내장 `DSH 0.2.1-alpha.3`, `Manual` 모드) + `Qwen 4 35B A3B (GSQ-RCO-IQ2_S)`** (별도 패치 미주입 · `Ko Gate`/다국어 보정 LoRA 미적용 순정 상태, Windows)
> - **동작이 확인되었다는 것이 출력·판단 품질을 보장하는 것은 아니다.** 하네스 절차·안전장치·도구가 돌아간다는 뜻일 뿐, 추론·작문 품질이나 누락·언어 혼입·영문 전환 없음을 보증하지 않는다.
> - 모든 오픈웨이트 모델·양자화·설정·OS에서 동일한 동작을 장담할 수 없으며, `dsh`·Strata 업데이트나 외부 웹 페이지 구조 변경에 의해 언제든 깨질 수 있다. 다른 로컬 코딩 하네스를 배제하는 것이 아니라 실측 범위가 `dsh`·Strata 계열에 한정되어 있다는 뜻이다.
> - 이 스킬은 `.dsh/skills/`에 위치해 `dsh` 계열만 읽으며, Claude Code·Google Antigravity·일반 git 환경에는 영향을 주지 않는다.

## 1. 절대 어기지 말 핵심 규칙 (Non-Negotiable)

1. **로컬 LLM 전제 및 자동 세션 가드 부재 한계**: `dsh`에는 `.claude/settings.json`·`.agents/hooks.json`을 신뢰성 있게 강제하는 자동 세션 가드 훅이 없다. 이 구성은 **텔레메트리를 끈 로컬 LLM 전용 환경**을 전제로 하며, 사용자가 외부 클라우드 프로바이더 LLM을 `dsh`에 직접 붙이는 경우를 스킬 하네스가 자동 인식·차단해 주지 못한다. 세션 첫 작업 전 현재 연결이 로컬인지·개인정보 공유 범위가 사용자 책임임을 1회 고지·확인한다(사용자가 이번 프롬프트에서 이미 로컬 전용·동의를 밝혔으면 중복 중단 없이 진행).
2. **외부 반출 전면 금지**:
   - `main` 브랜치·하네스 파일·커밋 메시지·원격 저장소에 개인 기록을 남기지 않는다.
   - `subagent` 호출 시 클라우드 API 모델을 절대 지정하지 않고 **로컬 모델 라우트만** 사용한다.
   - 공개 웹 검색·열기(`web_search`, `web_fetch`)는 기업 3축·평판 조사 및 잔여 사실 확인에만 쓰며, 실행 전 **검색어·범위·상한을 사용자에게 먼저 보여 승인**받고 검색어에 실명·연락처·학교·이력 등 개인정보를 한 글자도 넣지 않는다.
3. **128K 컨텍스트 절약 규율 (스킬 중복 적재·재독 금지)**:
   - 지금 요청에 해당하는 **담당 도메인 스킬 1개만** `skill` 도구로 불러온다. `llm-wiki-maintainer`는 위키 스키마(`AGENTS.md`)를 신설·개정하거나 위키 구조 전체를 감사할 때만 부르며, 일상 자료 적재 시 함께 불러오지 않는다.
   - 이미 불러온 `SKILL.md`를 `read`로 다시 읽지 않는다. 필요한 세부 템플릿·스크립트만 해당 경로에서 바로 연다.
4. **기계적 검증은 스크립트 우선**:
   - 번호·형식·해시·근거 점검은 머리로 세지 않고 반드시 `python -X utf8`로 번들 스크립트(`check_records.py`, `check_commit_msg.py`, `extract_source.py`, `copy_handoff.py`)를 실행해 결과를 확인한다.
5. **로컬 모델 날조·잠금 이탈 방지**:
   - 원본에 없는 수치(예: "체감상 절반 이상"을 "50%"로 변환, 미확인 만료일 단정)를 만들지 말고 원문 표현 그대로 옮기되 `점검: 안 함` 또는 `career/questions.md`에 남긴다.
   - `tailor-application` 3중 잠금(회사 배경 자료 + 사용자 확인된 `synthesis/` information + 이번 작성 지시) 중 하나라도 없으면 예시·맛보기 문장도 절대 쓰지 않는다.

## 2. 하네스 도구·파일 포맷 매핑 표

| `job_manager` 문서 표기 (Claude / Antigravity) | DeepSeek Harness (`dsh`) 대응 도구 | 주의사항 |
|---|---|---|
| `Read` / `read_file` | `read` (텍스트) · `read_image` (PNG/JPG/WebP/GIF) | **`dsh`의 `read`는 바이너리 거부, `read_image`는 이미지만 지원해 `.pdf`를 직접 읽지 못함.** `.pdf` 파일은 반드시 `python -X utf8 tools/extract_source.py extract "<경로>"`로 해독(`pdfcraft-cli` 미설치 시 안내된 설치·수동 변환 대안을 그대로 전달) |
| `Write` / `write_file` | `write` | UTF-8, LF 줄바꿈 유지. `originals/`·`career/raw/` 기존 파일 덮어쓰기 금지 |
| `Edit` / `edit_file` | `edit` | 기존 파일 일부 수정 시 전체 덮어쓰기 대신 `edit` 우선 |
| `Glob` / `Grep` | `glob` / `grep` | 프로젝트 폴더 안과 사용자가 지정한 경로로 한정 |
| `Bash` / `run_command` | `pwsh` (Windows) / `bash` (POSIX) | Windows PowerShell 5.1에서는 `&&`·`||` 금지(`;` 사용), Python은 항상 `python -X utf8` |
| `Skill` | `skill` | `.agents/skills/`와 `.dsh/skills/` 자동 인식 |
| `AskUserQuestion` / `ask_question` | `ask_user_question` (또는 일반 대화 텍스트 1질문) | 아직 확인되지 않은 사실 질문에 보기·선택지 제시 금지(`AGENTS.md` §2) |
| `Agent` / `swarm(action="add")` | `subagent` (`provider: spawn`) | `subagent_fork` 절대 금지(§5). 단일 GPU 보호를 위해 1개씩 순차 호출 |
| `.claude/settings.json` / `.agents/hooks.json` | 자동 실행 안 됨 | §1 규칙 1에 따라 에이전트가 세션 첫 작업 전 1회 고지·확인으로 대체 |

## 3. 샌드박스·웹 검색·Windows `.githooks` 경계

### 3.1 `workspace-write` 샌드박스에서의 프로젝트 밖 파일 처리
- 프로젝트 밖 파일은 `pwsh`로 `python -X utf8 .agents/skills/career-record-keeper/scripts/copy_handoff.py "<밖의 경로>" "originals/<자료 이름>"`를 한 번 불러 복사한다(바이트 복사·덮어쓰기 거부·지문 대조). 끝 코드 0이면 출력의 마지막 지문 줄을 대장 `## 파일`에 그대로 적는다. 0이 아니면 지문 줄이 없다: 3이면 다른 자료 이름의 폴더로 다시 부르고, 1이면 한 번만 다시 부르고, 2·4이거나 또 1이면 출력된 이유를 사용자에게 알리고 멈춘다. 5(검증되지 않은 사본이 남음)면 그 사본을 대장에 등록하지 않고 사용자에게 알리고 멈춘다.
- **`read`로 읽고 `write`로 다시 써서 복사하지 않는다.** `read` 결과에는 마지막 줄바꿈 같은 바이트가 보이지 않아 사본이 원본과 달라지고, 바이너리는 옮길 수 없다. 셸·스크립트 호출이 거부되거나 샌드박스에 막히면 다른 도구로 우회하거나 내용을 지어내지 말고, 막힌 경로를 한 줄로 알리고 사용자가 직접 복사해 달라고 안내한다.

### 3.2 승인제 공개 웹 검색 및 폴백 경계 (우회 크롤링 금지)
- `weigh-career-options` 3축 기업 조사와 `career-record-keeper` 잔여 사실 외부 확인은 `web_search`가 정상 동작할 때만 수행한다(실행 전 검색어·상한·출처 구분 사전 승인 필수).
- **`web_search` 부재·오류·차단 시 즉시 폴백**:
  - `web_search` 도구가 도구 목록에 없거나, `no usable web provider`·차단·레이트리밋(`HTTP 202/429`)·세션 상한 도달 응답을 받으면 **`web_fetch`로 검색엔진(DuckDuckGo·Bing·Naver·Mojeek·Marginalia·Wikipedia 검색 API 등)이나 임의 추측 도메인을 우회 호출·크롤링하지 않는다.**
  - 검색 도구가 보이지 않을 때 하네스 설치 폴더·패치·플러그인 파일(`.mjs` 등)을 프로젝트 밖에서 찾거나 셸로 직접 실행하려 하지 않는다.
  - 사전 학습 지식으로 평판·재무·사실을 채우지 않고 즉시 `모름(웹 검색 비활성/차단)`과 해당 축 `- 조사 상태: 차단됨 (YYYY-MM-DD, 사유)` 폴백 절차로 내려앉아 사용자가 URL이나 자료를 직접 건넬 수 있음을 안내한다.
  - `web_fetch`는 `web_search`가 반환한 결과 URL이나 사용자가 직접 지정한 확정 공개 URL 열람에만 사용한다.

### 3.3 Windows `workspace-write` 샌드박스에서의 `.githooks` 커밋 경계
- Windows `dsh` `workspace-write` 샌드박스(Low-IL 제한 토큰)에서는 Git for Windows가 `.githooks/*`(`#!/bin/sh`) 실행 시 호출하는 MSYS2 `sh.exe`가 `couldn't create signal pipe, Win32 error 5`(`0xC0000142` / `-1073741502`)로 크래시한다.
- **`--no-verify`로 훅을 우회하거나 `core.hooksPath`를 끄지 않는다.** `.githooks/` 파일도 수정하지 않는다.
- `git commit`이 `sh.exe` 크래시(`Win32 error 5` / `-1073741502`)로 실패하면 `sh.exe`나 `.githooks`를 추가 디버깅하며 스텝을 낭비하지 말고, ① `check_records.py career` 오류 0건 확인 → ② `git add -f career/...` 스테이징(`originals/`·`for-agent/` 미포함 확인) → ③ `check_commit_msg.py` 통과 확인까지만 마친 뒤, **사용자가 외부 터미널에서 실행할 커밋 명령 한 줄(`git commit -F ...` 또는 `git commit -m "..."`)만 안내하고 마무리한다.**
- **미커밋 누적 방지**: 새 세션 시작 시 `git status --short`에 이전 세션의 미커밋 `career/` 파일이 남아 있으면, 새 자료를 적재하기 전에 먼저 외부 터미널 커밋부터 권장한다(Windows 전용 제약이며, macOS/Linux `dsh`는 별도 실측 전).

### 3.4 Strata 앱(내장 `dsh` 계열) 특이 사항
- Strata 앱(및 동계열 포크)은 `integrations/dsh/` 패치를 따로 주입하지 않고 앱 설정 그대로 저장소 폴더를 열어 `.dsh/skills/`를 읽는다.
- Strata `Manual` 모드는 Windows 제한 토큰(`workspace-write`) 대신 승인 카드 방식으로 동작하므로, §3.3의 `Win32 error 5` 제약 없이 앱 안에서 `.githooks` 커밋이 바로 동작한다.
- Strata 호스트의 로컬 자동 기억(`strata-memory`)은 영문 답변 조건에 맞으면 같은 PC의 로컬 DB(`~/.strata/data/memory/cognitive.db`)에 요약이 저장될 수 있다(외부 전송은 아님).
- 채팅 답변 자체에 간헐적 언어 혼입이나 영문 전환이 나올 수 있으나 기록 파일(`career/`)은 `check_records.py`(`script_mix.py`)와 §5 4번 절차로 점검·부분 수정한다.

## 4. 무맥락 리뷰(`career-fresh-review`) dsh 실행 규약

| 항목 | DeepSeek Harness (`dsh`) 규약 |
|---|---|
| 띄우는 도구 | `subagent` (`spawn` 공급자). **`subagent_fork`는 대화 이력을 상속하므로 절대 사용 금지.** |
| 실행 전 승인 | 띄우기 전에 로컬 모델명·호출 횟수·전달 분량(꾸러미 경로)을 알려 사용자 승인을 받는다(`AGENTS.md` §4.1). |
| 단일 GPU 순차 제한 | 로컬 단일 슬롯 OOM·타임아웃·KV 캐시 증발을 막기 위해 **`subagent`는 반드시 1개씩 순차 호출**한다(병렬 `subagent` 호출 금지). 참고: `subagent` 실전 실행은 아직 120B에서 미실측 상태이므로 실패 시 아래 폴백을 따른다. |
| 읽기 전용 강제 | 지시문 첫머리에 `career-fresh-review` §4 계약("파일을 수정·생성·삭제하지 말고, 지정된 꾸러미 파일만 읽고 판정 결과만 반환")과 접근 금지 경로(`career/`, `preferences/`, `originals/`, `for-agent/`, `legacy/`, `docs/`)를 명시한다. |
| 도구 부재·실패 시 | `subagent`가 꺼져 있거나 로컬 슬롯 부족·오류로 실패하면 같은 대화에서 대신 검토하지 말고 `안 함 (사유)` 표기 및 수동 새 세션용 꾸러미 안내 규약을 따른다. |

## 5. 128K·양자화 로컬 모델 실행 절차 규율

1. **초기 탐색 2스텝 이내**: Step 1에서 담당 도메인 스킬 1개 + `preferences/communication.md`(존재 시) + 대상 원본을 읽고, Step 2에서 `pwsh` 1회로 `git` 상태·`.githooks`·브랜치·`--fingerprint`를 묶어 확인한다. **`check_records.py` 소스코드를 열독하지 말고** 템플릿대로 다 쓴 뒤에 실행한다. 다시 돌리는 것은 4번의 섞임 고치기(최대 3바퀴)와 3번의 지문 줄 바로잡기 때뿐이다.
2. **상대 경로 고정**: `write`·`edit`·`read`·`grep` 호출과 보고서 마크다운 링크 모두 작업 폴더 기준 상대 경로(`career/sources/P-0001.md`)만 사용한다(긴 Windows 절대 경로의 양자화 깨짐 방지).
3. **1회 1자료 · 턴당 2~3파일 병렬 작성 후 단일 검증**: 요청된 원본 1건만 완결 처리하고, `write`는 턴당 2~3개씩 묶는다. `check_records.py career` 오류 0건이 확인되고 `다른 문자가 섞임` 경고를 4번대로 처리했으면 같은 파일을 재독하거나 불필요한 `todo_write`를 반복하지 않고 바로 커밋·보고로 마무리한다. `대장의 지문과 파일의 지문이 다름` 오류가 나면 대장의 지문을 파일 지문으로 바꿔 적지 않는다: 그 줄을 이번에 새로 적었고 아직 커밋하지 않았으면(옮겨 적기 실수) `--fingerprint` 출력 줄을 그대로 복사해 바꾸고, 이미 커밋된 줄이면 원본이 바뀐 것일 수 있으므로 고치지 않고 보고하고 멈춘다.
4. **다른 문자 섞임·한글 깨짐 고치기 (다시 쓰기 금지)**: 로컬 모델은 한국어 글에 다른 언어 조각(`名义`, `nhỏ`, `요건에direct`)이나 깨진 글자(`\ufffd`)를 섞을 수 있다. 섞였다고 알아챘거나 `check_records.py`가 `다른 문자가 섞임` 경고(`파일:줄`과 조각)를 내면:
   - **파일 전체를 `write`로 다시 쓰지 않는다.** 다시 생성하면 섞임도 다시 생기고, 큰 호출에서 `file_path` 같은 인자가 빠지기 쉽다.
   - **먼저 조각마다 남길지 고칠지 가른다.** 같은 표기(한글에 붙은 영어면 그 영어 낱말)가 원본(`originals/`의 파일·`career/raw/`)에 있으면 남긴다: 한자 이름, 외국 고유명사, 도구 이름·단위 같은 표기. 원본을 열어 확인하고, 원본을 읽을 수 없어 확인하지 못한 조각도 고치지 않고 남긴다. 맞는 글자를 "고치면" 날조가 된다.
   - 원본에 같은 표기가 없는 조각만 `edit`로 한 곳씩 고치고(`old_string`은 조각이 든 짧은 구절), `check_records.py`를 다시 돌린다. 고치고 다시 돌리기는 최대 3바퀴까지 한다.
   - 같은 조각이 두 번 고쳐지지 않으면(편집 실패 또는 새로 섞임) 쉬운 낱말로 바꿔 쓴다.
   - 남긴 조각과 3바퀴 뒤에도 남은 조각은 `파일:줄`과 이유(원본에 있음 / 원본 확인 못 함 / 못 고침)를 보고에 적는다. 이 경고는 검사할 때마다 다시 나오며, 이유를 보고했으면 커밋을 막지 않는다.
   - `career/raw/`에 대한 경고(깨진 글자가 있음, 읽지 못함)는 고치지 않는다(원본 수정 금지). 사용자에게 그대로 알린다.
   - 스크립트가 잡지 못하는 한글 안의 깨짐(`미답답`, `인쿼리`)이 있을 수 있으니 고친 줄 주변을 한 번 다시 읽는다.
   - `edit`·`write`가 거부되면 사람이 거부한 것으로 보고 다시 시도하지 않되, 무엇을 못 고쳤는지 `파일:줄`로 보고한다.
5. **Windows PowerShell 5.1 안전 문법**: 명령 연결에 `&&`·`||` 대신 `;`를 쓰고, 파일 쓰기는 리다이렉션(`>`, 기본 UTF-16LE 오염 위험) 대신 반드시 `write`/`edit` 도구를 사용한다.

## 6. 작업 종료 전 자체 점검표

- [ ] `career/`(개인 브랜치) 밖에 개인정보를 기록하지 않았고 `originals/`·`career/raw/`를 수정하지 않았는가?
- [ ] 기록 적재·수정 작업이면 `python -X utf8 .agents/skills/career-record-keeper/scripts/check_records.py career` 통과를 확인했는가? `다른 문자가 섞임` 경고를 §5 4번대로 고쳤고, 남긴 것(원본에 있음 / 원본 확인 못 함 / 3바퀴 뒤 못 고침)을 `파일:줄`과 이유로 보고했는가? 대장 지문을 파일 지문으로 바꿔 적지 않았는가?
- [ ] 밖의 파일을 `copy_handoff.py`로만 복사했는가(읽고 다시 쓰지 않았는가)?
- [ ] 원본에 없는 수치·경력을 지어내거나, 잠금 미충족 상태에서 지원서 예시를 쓰지 않았는가?
- [ ] `web_search` 부재·차단 시 `web_fetch`로 검색엔진을 우회하지 않고 폴백했는가?
- [ ] 응답 본문을 비우지 않고, 지금 볼 핵심 파일(1~2개)과 다음 결정 1개를 명확히 적었는가?
