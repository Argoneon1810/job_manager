# 로컬 모델로 쓰기 — DeepSeek Harness 가이드 (실험) (`guides/local-dsh.md`)

> [← 대문 (`README.md`)](../README.md) · [처음 설정](getting-started.md) · [포맷과 선택 도구](optional-tools.md) · [개인 기록·브랜치 보안](privacy-and-branches.md) · [구조와 스킬](architecture-and-skills.md)

이 가이드는 **번거로움을 감수하더라도 이력서와 개인정보를 클라우드 LLM으로 보내고 싶지 않은 사용자**를 위해, 내 PC(또는 로컬망)의 오픈웨이트 모델과 순정 **DeepSeek Harness (`dsh`)**로 `job_manager`를 실행하는 방법을 정리합니다.

---

## 1. 시작하기 전 30초 판별

| 지금 내 상황 | 권하는 경로 |
|---|---|
| 취업·이직 준비를 가장 빠르고 편하게 시작하고 싶다 | **이 가이드 대신 [처음 설정](getting-started.md)(Claude Code · Google Antigravity)으로 돌아가세요.** 로컬 모델 설정은 시간이 더 걸리고 모델 품질 편차가 큽니다. |
| 이미 내 PC(또는 로컬망)에 **128K 이상 컨텍스트**의 OpenAI 호환 로컬 모델(llama.cpp · LM Studio · Ollama · vLLM · 로컬 릴레이 등)과 `dsh`를 띄울 수 있고, 개인정보를 클라우드로 보내지 않는 것이 최우선이다 | 아래 절차대로 진행하세요. |

> **검증 범위 · 취약성 · 격리 고지 (반드시 확인)**
> - **단일 조합 실측**: 이 연동(`.dsh/skills/`, `integrations/dsh/`)은 **순정 DeepSeek Harness `0.2.3-alpha.4` + `Qwen 3.8 Flash Next 120B (IQ3-XXS)` (128K 컨텍스트 튜닝, Windows)** 조합에서만 동작이 확인되었습니다.
> - **보증 불가**: 모든 오픈웨이트 모델·양자화·컨텍스트 크기·OS(macOS/Linux 미실측)에서 같은 결과를 장담할 수 없습니다. 특히 **컨텍스트가 64K 미만이면 첫 턴 기본 점유(~25K 토큰) 때문에 정상 동작하지 않습니다(권장 최소 128K).**
> - **업데이트 파손 가능**: `dsh`는 프리뷰 단계 도구이므로 `dsh` 버전 업데이트나 외부 검색 페이지 구조 변경에 의해 패치·검색 플러그인이 언제든 깨질 수 있습니다.
> - **비-`dsh` 환경 무영향**: 이 구성은 `dsh` 전용 경로(`.dsh/skills/`, `integrations/dsh/`, 저장소 밖 `~/.config/job-manager/dsh/`)에만 머물며, Claude Code·Google Antigravity·일반 git 환경과 `.githooks/`에는 영향을 주지 않습니다.

---

## 2. 데이터 흐름 투명표 (무엇이 어디로 가는가)

| 데이터 | 가는 곳 | 차단·주의 사항 |
|---|---|---|
| 내 이력서·경력·대화·로컬 파일 | **내가 지정한 로컬 모델 주소(`baseURL`)만** | 패치가 DeepSeek 텔레메트리·계정·피드백·클라우드 모델 플러그인 20종을 전부 비활성화하고 `DSH_TELEMETRY_DISABLED=1`을 적용. `DSH_HOME`을 `~/.config/job-manager/dsh/home/`으로 분리해 기존 `~/.dsh/`의 클라우드 키·대화 이력과 섞이지 않음 |
| 회사 3축 공개 조사 (선택 Opt-In 시) | **승인한 회사명·공개 키워드만** 네이버 웹·구글 뉴스 RSS·Bing RSS | **기본값은 꺼짐(`search: false`).** 사용자가 켠 경우에도 실명·연락처·이력서 내용은 검색어에 넣지 않음(소규모 1~3곳 단건용, 분당 6회·세션당 15회 상한) |
| 세션 시작 자동 차단 가드 훅 | **동작하지 않음 (`dsh` 미지원)** | 로컬 LLM 전제이므로 텔레메트리 차단 상태에서는 외부 전송이 없으나, **사용자가 외부 클라우드 LLM 주소로 바꿔 붙이는 경우를 스킬 하네스가 자동 차단해 주지 못함** (`prepare_patch.py`는 외부 인터넷 주소를 기본 거부함) |
| 파일 쓰기·명령 실행 권한 | **워크스페이스 내부 + 사용자 승인제(`approval: ask`)** | 기본 `workspace-write` + `approval: ask`를 유지하며, 무인 자동 승인(`approval: never`) 프리셋은 포함하지 않음 |

---

## 3. 사전 준비 (실행 전 확인)

1. **로컬 모델 서버 (128K 컨텍스트 이상)**가 켜져 있고 OpenAI 호환 주소(예: `http://127.0.0.1:8080/v1`)로 접속 가능해야 합니다.
   - Ollama 등 일부 도구는 기본 컨텍스트가 4K~8K로 잡혀 있으므로, 모델 실행 시 반드시 컨텍스트를 **128K(131,072)** 이상으로 올려야 합니다.
2. **git 유출 방지 훅**을 켭니다(최초 1회):
   ```sh
   git config core.hooksPath .githooks
   ```
   또한 `git config user.name`과 `git config user.email`이 비어 있으면 커밋이 실패하므로 미리 설정해 둡니다.
3. **`.pdf` 이력서·증명서를 읽을 경우 (`pdfcraft-cli` 선택 설치)**:
   - Claude Code·Antigravity와 달리 **`dsh`에는 `.pdf` 내장 읽기 기능이 없습니다**(`read`는 바이너리 거부, `read_image`는 이미지만 지원).
   - `.docx`·`.hwpx`·`.pptx`·`.zip`·`.mht`는 `tools/extract_source.py`가 추가 설치 없이 바로 읽습니다.
   - `.pdf` 파일도 바로 읽고 싶다면 무계정·무텔레메트리 오픈소스 도구인 [`pdfcraft-cli`](https://github.com/storytold/pdfcraft/releases)(MIT OR Apache-2.0)를 설치하세요. 미설치 상태에서도 오류로 멈추지 않고 텍스트 변환 대안을 안내합니다(상세: [포맷과 선택 도구](optional-tools.md)).

---

## 4. 격리 패치 준비 및 실행 (3단계)

이 저장소는 전역 `~/.dsh/` 설정을 덮어쓰거나 패키지를 자동 설치하지 않습니다. 아래 도우미는 **저장소 밖 `~/.config/job-manager/dsh/`**에 격리 폴더와 패치 파일 1개만 만들고, 사용자가 직접 복사해 실행할 명령을 출력합니다.

1. 저장소 루트 폴더에서 로컬 패치 도우미를 실행합니다.
   ```sh
   python -X utf8 integrations/dsh/prepare_patch.py
   ```
   - `dsh`를 `PATH`가 아니라 별도 경로에 빌드해 두었다면 `--dsh-cmd "node /경로/apps/cli/lib/bin.js"`를 붙입니다.
   - 도우미가 묻는 항목은 3가지뿐입니다: ① 로컬 모델 주소(`baseURL`), ② 모델 ID, ③ 선택 무계정 공개 검색 플러그인을 켤지 여부(**기본 `N` = 완전 오프라인**).
   - 입력한 주소가 로컬/사설망이 아닌 외부 인터넷 주소이면 안전을 위해 기본 차단합니다.
2. 도우미가 출력한 **`[1] 패치 호환 자가 점검`** 명령(`--dump-config`)을 먼저 실행해 `EXIT=0`을 확인합니다.
   - 만약 `dsh` 버전 변경으로 `EXIT=0`이 나오지 않으면 패치가 깨진 상태이므로, 억지로 진행하지 말고 아래 §6 복구 절차를 따르세요.
3. 도우미가 출력한 **`[2] dsh web 실행`** 명령으로 브라우저 GUI를 엽니다.
   - 저장소 안 `.dsh/skills/dsh-job-manager-adapter/SKILL.md`는 `dsh`가 자동으로 인식하므로 별도 복사가 필요 없습니다.
   - 브라우저 화면에서 에이전트가 호출하는 도구와 경계 밖 승인 카드를 눈으로 보며 작업할 수 있습니다.

---

## 5. 실사용 시 꼭 알아 둘 4가지

1. **체감 소요 시간과 중단 복구**:
   - 대형 로컬 모델(예: 120B 양자화)은 한 단계에 **30초~2분**, 이력서 1건 정리에 **5~15분** 걸릴 수 있습니다. 브라우저 GUI에서 도구 호출이 진행 중이면 멈춘 것이 아니므로 기다려 주세요.
   - 도중에 끊겼더라도 `career/` 기록은 순수 마크다운이라 손상되지 않습니다. 아래 명령으로 무결성을 바로 확인하거나 새 대화에서 `"이어서 점검해 줘"`라고 말하면 미완성 파일만 이어서 처리합니다.
     ```sh
     python -X utf8 .agents/skills/career-record-keeper/scripts/check_records.py career
     ```
2. **Windows `workspace-write`에서의 커밋 절차 (Windows 전용)**:
   - Windows `dsh`의 `workspace-write` 샌드박스에서는 `.githooks/pre-commit` 실행 시 Git의 MSYS2 `sh.exe`가 Windows 제한 토큰과 충돌(`Win32 error 5`)해 에이전트 내부 `git commit`이 실패합니다.
   - 훅 보호를 유지하기 위해 `--no-verify`로 우회하지 않으며, 에이전트가 검사·스테이징(`git add -f`)·커밋 메시지 검증까지만 마친 뒤 **외부 터미널에서 실행할 커밋 명령 1줄**을 안내합니다. 그 1줄을 일반 PowerShell 창에 붙여 넣어 커밋하세요(미커밋 기록이 여러 세션 쌓이지 않게 작업이 끝날 때마다 커밋하는 편이 안전합니다).
3. **무계정 공개 검색 플러그인 사용 한계 (Opt-In 시)**:
   - `local-public-search.mjs`는 **1~3곳 소규모 단건 회사 확인용**입니다. 사용자 집 IP가 검색엔진에서 CAPTCHA·차단되지 않도록 분당 6회·세션당 15쿼리 상한이 걸려 있습니다.
   - 채용박람회처럼 10곳 이상을 한꺼번에 조사할 때는 이 플러그인을 쓰지 말고, 기본 오프라인 모드(사용자가 브라우저에서 확인한 URL/자료 투입)나 본인이 직접 선택한 검색 MCP·API 키를 연결하세요.
4. **무맥락 리뷰(`subagent`) 제한**:
   - 로컬 단일 GPU 환경 보호를 위해 `subagent`는 1개씩 순차 호출만 허용하며, 병렬 리뷰는 실행하지 않습니다(현재 120B에서 `subagent` 실전 실행은 미검증 상태이며, 실패 시 수동 새 세션용 꾸러미 안내로 폴백합니다).

---

## 6. 패치가 깨졌거나 그만 쓰고 싶을 때 (완전 원복)

`dsh` 업데이트나 외부 검색 페이지 변경으로 패치·플러그인이 깨져도 **내 커리어 위키(`career/`)와 개인 브랜치(`personal/*`)는 100% 그대로 보존됩니다.**

- **검색 플러그인만 깨진 경우**: `prepare_patch.py`를 `--enable-public-search` 없이 다시 실행하면 즉시 완전 오프라인 안전 모드(`search: false`)로 돌아갑니다.
- **`dsh` 연동을 완전히 치우고 싶은 경우**: 저장소 밖 격리 폴더 1개만 지우면 패치·대화 이력·설정이 흔적 없이 삭제됩니다.
  - Windows PowerShell: `Remove-Item -Recurse -Force "$env:USERPROFILE\.config\job-manager\dsh"`
  - macOS / Linux: `rm -rf ~/.config/job-manager/dsh`
- **다른 에이전트로 이어 쓰기**: `career/`와 `personal/*`는 하네스 독립 포맷이므로, 같은 폴더를 Claude Code나 Google Antigravity로 열면 방금까지 쌓은 기록에서 그대로 이어 갈 수 있습니다.
