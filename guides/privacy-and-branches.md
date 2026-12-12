# 개인 기록 보관·브랜치·유출 방지 (`guides/privacy-and-branches.md`)

> [← 대문 (`README.md`)](../README.md) · [처음 설정](getting-started.md) · [포맷과 선택 도구](optional-tools.md) · [구조와 스킬](architecture-and-skills.md) · [로컬 모델·dsh (실험)](local-dsh.md)

이 저장소는 공개할 수 있는 하네스 본체와 개인 커리어 기록을 **브랜치와 git 훅**으로 분리해 관리합니다. 이 문서는 어떤 파일이 어디에 저장되고, 실수로 외부에 새는 일을 어떻게 막는지 설명합니다.

---

## 1. 브랜치와 폴더별 보관 위치

| 구분 | 포함되는 파일 | 원격 푸시 | 비고 |
|---|---|---|---|
| `main` (공유용 브랜치) | 하네스 본체(`AGENTS.md`, `CLAUDE.md`, `.claude/skills/`, `.agents/skills/`, `.dsh/skills/`, `integrations/dsh/`, `tools/`, `guides/`, `.githooks/`, `README.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, 빈 폴더 `.gitkeep`) | 가능 | 개인 기록·대화 선호 없음 |
| `personal/<이름>` (개인 브랜치) | `main` 내용 + 개인 커리어 위키(`career/`, 개인 노하우 팩 `career/knowhow/` 포함) + 대화·전달 선호(`preferences/communication.md`) | **git 훅이 차단** | 로컬 전용. 원격 어디에도 푸시하지 않음 |
| 커밋 제외 폴더 (로컬 디스크 전용) | `originals/`, `for-agent/`, `legacy/` | `.gitignore` 무시 · 공개 브랜치 커밋 및 모든 원격 푸시 훅 차단 | `personal/*`에서 `git add -f` 강제 커밋은 훅이 막지 않으므로 강제 추가하지 말 것. 원격에 올라가지 않으니 **원본 백업은 직접 관리** |

- `career/`와 `preferences/`는 `.gitignore`에 등록되어 `git add .` 실수로 섞이지 않습니다. 개인 브랜치에서만 에이전트가 경로를 지정해 `git add -f`로 추적합니다.
- 비공개 취업특강·내부 교육자료·출처 불명 작성 가이드는 `career/things/`에 적재한 뒤 `build-knowhow-pack`으로 개인 브랜치 전용 `career/knowhow/` 노하우 팩으로 가공해 쓸 수 있습니다. 이 노하우 팩은 `main`에 승격하거나 수동 발췌 복붙하지 않습니다.

---

## 2. `.githooks/`가 차단하는 5가지

훅을 켜 두면(`git config core.hooksPath .githooks`) 아래 5가지를 자동으로 막습니다.

1. **`main` 등 `personal/*` 외 브랜치 커밋 차단 (`pre-commit`)**: `career/`, `preferences/`, `originals/`, `for-agent/`, `legacy/`, `docs/`, `.agents/overrides/` 파일의 커밋 차단(빈 폴더 유지용 `.gitkeep`만 예외).
2. **`main` 등에 개인 브랜치 병합 커밋 차단 (`pre-merge-commit`)**: 개인 기록이 담긴 `personal/*` 브랜치를 공유 브랜치로 합치는 병합 커밋 차단(Git 특성상 Fast-Forward 병합 시에는 `pre-merge-commit`이 호출되지 않으며, 이후 `pre-push`가 이력 전체를 검사해 원격 푸시를 차단).
3. **개인 브랜치 및 개인 기록·커밋 금지 파일 이력 푸시 차단 (`pre-push`)**: `personal/*` 브랜치 자체와, 브랜치 이름을 바꾸더라도 이력·트리에 개인 경로 파일 또는 `.job-manager.risk.json`이 포함된 푸시 모두 차단.
4. **민감 패턴 차단 (`pre-commit`)**: 공개 대상 파일에 전화번호·주민등록번호·일반 이메일 형식이 들어가면 차단(`noreply` 주소 등 예외 처리).
5. **로컬 고위험 설정 파일 브랜치 불문 커밋 차단 (`pre-commit`)**: 루트 `.job-manager.risk.json`은 `main`뿐 아니라 `personal/*` 브랜치에서도 `git add -f` 강제 커밋까지 원천 차단(푸시 역시 3번 `pre-push`에서 차단).

### 2.1 보안 한계와 면책 조항

`.githooks/`는 실수로 개인 기록이 공개 브랜치나 원격 저장소에 올라가는 일을 줄이기 위한 **보조 안전장치(best-effort)**이며, 모든 유출 경로를 기술적으로 원천 차단할 수 없습니다. 아래 경우에는 훅이 동작하지 않거나 유출을 막지 못합니다.

- `git config core.hooksPath .githooks`가 꺼져 있거나 훅 파일이 수정·삭제된 경우
- `git commit --no-verify`, `git push --no-verify`처럼 훅 검사를 건너뛰는 강제 명령을 실행한 경우
- 하네스를 거치지 않고 사용자가 직접 `main` 등 공유 브랜치로 이동해 개인정보 파일을 강제 추가·커밋·푸시하거나, GitHub 웹 UI·외부 Git GUI 클라이언트로 직접 업로드·편집한 경우
- 민감 패턴 정규식(전화번호·주민등록번호·이메일)에 걸리지 않는 일반 서술형 개인정보(실명, 상세 주소, 학력·경력, 사진 파일 등)를 공개 대상 파일에 직접 기재한 경우

본 저장소는 [Apache License 2.0](../LICENSE) §7(무보증)·§8(책임 제한)에 따라 **"있는 그대로(AS IS)"** 제공됩니다. 브랜치 관리, 커밋·푸시 전 최종 확인, 개인정보 보호 및 유출 방지에 대한 최종 책임은 전적으로 사용자 본인에게 있으며, 제작자와 기여자는 훅 우회·오사용·미활성 등으로 발생한 유출이나 손해에 대해 책임을 지지 않습니다.

훅이 정상 동작하는지는 임시 저장소에서 21개 시나리오로 언제든 검증할 수 있습니다.

- **macOS / Linux / Git Bash**:
  ```sh
  sh .githooks/test_hooks.sh
  ```
- **Windows PowerShell**:
  ```powershell
  & "C:\Program Files\Git\bin\bash.exe" .githooks/test_hooks.sh
  ```

---

## 3. 브랜치 전환 주의와 하네스 수정 방법 (`git worktree`)

- **개인 작업 폴더에서는 `personal/<이름>` 브랜치에 머무세요.** 같은 폴더에서 `main`으로 체크아웃하면 git이 작업 폴더에서 `career/`와 `preferences/` 파일을 치웁니다(삭제되는 것은 아니며 다시 `personal/<이름>`으로 돌아오면 복구됩니다).
- **하네스 본체(헌법·스킬·훅·가이드)를 고칠 때**는 개인 브랜치에서 기록과 섞어 고치지 말고, 별도의 `main` 워크트리(`git worktree add ../job_manager-public main`)에서 수정·커밋한 뒤 개인 작업 폴더(`personal/<이름>`)에서 `git merge main`으로 당겨오기만 합니다.

---

## 4. 외부 반출 통제 원칙

- **내부에는 빠짐없이 저장하고, 외부로는 사용자 지시 없이 하나도 내보내지 않습니다.**
- 외부 웹 검색이 필요할 때는 실명·연락처·점수·이력을 검색어에 절대 넣지 않으며, 사용할 검색어·범위·탐색 상한을 실행 전에 반드시 승인받습니다.
- 타사 도구로 실행하는 서브에이전트나 무맥락 리뷰어에 자료를 넘길 때도 불필요한 개인정보를 걸러내고 실행 직전에 매번 승인받습니다. 무맥락 리뷰어는 `preferences/`와 `career/` 전체에 접근하지 못하도록 금지 경로로 격리합니다.

---

## 5. 세션 시작 개인정보 보호 가드 훅과 `.job-manager.risk.json`

대화창 입력, 첨부 파일, 인박스(`originals/`, `for-agent/`), 에이전트가 읽는 로컬 파일은 모두 사용자가 현재 연결한 **LLM 프로바이더로 전송**됩니다. 공유 범위와 사전 마스킹 책임은 전적으로 사용자 본인에게 있으며, 실수로 마스킹 전 자료를 바로 전송하는 사고를 줄이기 위해 **세션 시작 개인정보 보호 가드 훅**(`tools/session_guard.py`, `tools/guards/`)이 기본 활성화되어 있습니다.

### 5.1 하네스별 동작 방식 (테스트 완료 2종)

| 하네스 | 훅 등록 파일 | 매 새 세션 1회 동작 |
|---|---|---|
| **Claude Code** | `.claude/settings.json` | 세션 시작 시 1줄 배너 표시 → 1턴 입력을 모델 호출 전 `block`으로 **완전 폐기**하며 고지문 출력 → 취소어(`취소`, `cancel` 등)·공백이 아닌 2턴 새 입력부터 가드 해제(`ack`) 후 같은 세션에서 정상 진행 |
| **Google Antigravity** | `.agents/hooks.json` | 세션 시작 배너(`metadata.user_markdown`, 0토큰; 단 CLI 등 일부 환경에서는 첫 입력 전에 보이지 않을 수 있음) → **1턴에 파일 첨부 없이 순수 확인어**(`확인`, `확인했습니다`, `동의`, `ack`, `ok` 등)만 보내면 즉시 `ack` 발급 후 개시. 일반 1턴 입력은 모델 전송 없이 즉시 `terminate`하고 해당 세션을 영구 봉인(`tainted`)하므로 새 세션을 열어 `확인`으로 시작 |
| **DeepSeek Harness (`dsh`, 실험)** | 자동 가드 훅 미지원 | 텔레메트리를 끈 로컬 LLM 전용 전제로 운영(자동 차단 훅 부재; 외부 클라우드 LLM 연결 시 자동 차단 불가 — 상세 경계 및 격리 `DSH_HOME` 설정은 [로컬 모델·dsh 가이드](local-dsh.md) 참고) |

- **두 하네스의 동작이 다른 이유(플랫폼 훅 규격 차이)**: Claude Code는 `UserPromptSubmit` `block` 시 1턴 입력을 2턴 문맥에서 완전히 폐기하므로 같은 세션에서 2턴을 이어가도 안전합니다. 반면 Google Antigravity는 `PreInvocation` `terminate`로 1턴 전송을 막더라도 그 입력이 세션 대화 기록에 그대로 남아, 같은 세션에서 2턴을 진행하면 차단했던 1턴 내용이 LLM으로 함께 전송되어 버립니다. 실수로 1턴에 민감 정보를 붙여 넣은 뒤 2턴에서 유출되는 사고를 막기 위해 Antigravity에서는 순수 확인어 1턴 개시와 일반 1턴 영구 봉인을 사용합니다.
- **기존에 열어 둔 세션에 훅이 뒤늦게 적용되는 경우**: `git pull`·`git merge` 등으로 훅이 도입·갱신되기 전에 이미 열어 둔 세션에는 `ack` 상태 파일이 없으므로, 세션 시작이 아니더라도 다음 일반 입력 시 1회 차단(Claude Code는 1턴 폐기 후 2턴 진행, Antigravity는 기존 세션 봉인 후 새 세션 개시)이 동작합니다.
- **도구 이중 방어 (`PreToolUse`)**: `ack` 확인 전 모든 도구 실행을 차단하며, 확인 이후에도 에이전트가 가드 설정·상태·훅 코드를 임의로 해제하지 못하도록 보호합니다.
- **상태 파일 위치**: `<git-common-dir>/job-manager-guards/`(비-git 복사본은 OS 임시 폴더)에 세션별 `notified`·`ack`·`tainted` 파일과 `guard-failures.log`를 저장합니다. `notified`는 7일, `ack`는 마지막 사용 후 90일 미사용 시 `SessionStart`에서 정리되며(90일 넘게 방치된 Antigravity 대화를 재개하면 새 세션으로 간주되므로 새 세션을 열어 시작하세요), `tainted-*`는 안전을 위해 자동 삭제하지 않습니다(이미 닫은 과거 세션의 `tainted-*`가 많이 쌓이면 사용자가 직접 지울 수 있습니다).

### 5.2 로컬 고위험 설정 (`.job-manager.risk.json`, 선택 사항)

위험과 책임을 충분히 이해한 상태에서 매 세션 확인을 끄거나, 하네스 개발을 위해 에이전트의 훅 코드 수정을 일시 허용하고 싶다면 **사용자가 직접** 저장소(또는 워크트리) 루트에 `.job-manager.risk.json` 파일을 만들어 편집합니다.

```json
{
  "schema_version": 1,
  "disable_session_privacy_gate": false,
  "allow_agent_hook_edit": false
}
```

- `disable_session_privacy_gate`: `true`로 두면 매 세션 1회 확인 차단을 생략합니다(세션 시작 배너에 해제 경고 표시). **이 값을 켜더라도 `.job-manager.risk.json`과 훅·가드 코드 보호는 해제되지 않습니다.**
- `allow_agent_hook_edit`: `true`로 두면 `main` 등 명명된 비-`personal/*` 브랜치에서만 에이전트의 훅·가드 코드 수정(`.claude/settings.json`, `.agents/hooks.json`, `.githooks/**`, `tools/session_guard.py`, `tools/guards/**`)을 허용합니다. `personal/*` 브랜치·detached HEAD·비-git 복사본에서는 `true`여도 거부되며, 개발이 끝나면 반드시 `false`로 되돌리세요.
- **영구 자가 보호**: `.job-manager.risk.json`과 `job-manager-guards/`는 어떤 설정으로도 에이전트의 수정·삭제·우회가 영구 차단됩니다(전용 읽기 도구로 상태·로그 확인만 허용). 또한 `.gitignore`와 `.githooks/`가 브랜치 불문 커밋·푸시를 막습니다.
- 파일 문법 오류, `schema_version != 1`, 문자열 `"true"` 같은 타입 오류 시 안전 기본값(`false`)으로 폴백합니다.

### 5.3 세션 가드 훅의 한계

- **OS 샌드박스가 아님**: 셸 명령 보호는 실수·편향 우회를 막는 페일세이프이며, 악의적 난독화까지 막는 OS 수준 샌드박스가 아닙니다.
- **Antigravity 1턴 대화 잔존 및 `SessionStart` 실행 시점 한계**: Antigravity는 `PreInvocation` `terminate`로 차단한 1턴 입력을 대화 기록에서 삭제하지 않으므로, 2턴 유출을 막으려면 일반 1턴 입력 시 세션을 영구 봉인하고 새 세션을 열게 할 수밖에 없습니다. 또한 CLI 등 일부 클라이언트에서는 `SessionStart`가 첫 사용자 입력 이후에 실행되어 첫 입력 전 사전 배너가 표시되지 않을 수 있으므로, 새 세션을 열면 먼저 `확인`/`동의`만 입력하는 습관(또는 위험 인지 후 `.job-manager.risk.json` 해제)이 필요합니다.
- **Antigravity 워크스페이스 훅 `fail-open` 및 페이로드 한계**: Antigravity 공식 규격상 Python 미설치·프로세스 크래시·타임아웃 시 훅이 통과(`fail-open`)할 수 있으며, `PreInvocation` 페이로드에 첨부 파일 목록 필드가 없어 1턴에 민감 파일을 첨부하면서 동시에 `확인`만 보내는 실수는 훅이 기계적으로 감지하지 못합니다. 반드시 첨부 없이 `확인`만 먼저 입력해 세션을 여세요. 또한 하위 세션 `ack` 상속에 쓰는 `rootConversationId`는 실측 런타임 필드이므로 향후 하네스 업데이트로 누락되면 안전 쪽(`conversationId` 폴백 + `guard-failures.log` 진단 기록)으로 동작해 하위 세션이 차단될 수 있습니다.
- **미지원 타 에이전틱 코딩 하네스**: Claude Code와 Google Antigravity 외의 에이전틱 코딩 하네스는 네이티브 라이프사이클 훅 규격과 1턴 차단 동작(폐기형/잔존형)이 다르므로, 이 저장소를 그대로 열어도 세션 가드·도구 보호 훅이 동작하지 않습니다. 다른 하네스에서 쓰려면 해당 하네스의 훅 설정·이벤트·페이로드를 이 저장소의 훅(`tools/session_guard.py`, `tools/guards/adapters.py`)에 정확히 매핑하고 1턴 차단 동작을 실측해 준비해야 합니다(헌법 `AGENTS.md` §4.1의 수동 고지 규칙만으로는 자동 차단 강제력이 제공되지 않음). 다른 하네스용 훅 매핑을 확인하셨다면 이슈나 PR로 기여해 주시면 감사하겠습니다.
- **세션 중반 인박스 투입**: 세션 시작 1회 확인을 통과한 뒤 같은 세션 중반에 새로 넣는 `originals/`·`for-agent/` 파일은 추가 차단 훅이 발동하지 않으므로, 투입 전에 아래 체크리스트로 먼저 마스킹하세요.

---

## 6. 실전 개인정보 마스킹 체크리스트

자료나 텍스트를 `originals/`·`for-agent/`에 넣거나 채팅창에 첨부하기 전에 아래 항목을 먼저 점검하세요.

| 구분 | 항목 | 권장 조치 |
|---|---|---|
| **제거·마스킹 권장** | 주민등록번호(뒷자리 포함), 여권·운전면허번호 | 파일·텍스트에서 완전히 삭제 또는 `******` 마스킹 |
| **제거·마스킹 권장** | 상세 주소(동·호수·지번), 본인 휴대전화번호, 개인 이메일 | 시·구 수준만 남기거나 `[연락처]`로 치환 |
| **제거·마스킹 권장** | 계좌번호, 가족 관계·가족 인적사항, 증명서 발급·문서확인번호, QR·바코드 | 필요 없으므로 삭제·검은 박스로 가림 |
| **제거·마스킹 권장** | 타인(팀원·추천인·지도교수·동료)의 연락처·실명 | 꼭 필요한 경우 외 익명화(예: `팀원 A`, `지도교수`) |
| **유지 권장** | 학교·전공·학위, 재직·활동 기간, 맡은 역할과 작업 사실, 공개 가능한 성과 수치 | 커리어 위키와 지원서 재료 작성에 필요한 핵심 사실이므로 유지 |

---

## 7. 클라우드 자동 동기화 폴더 및 MCP 서버 경유 주의

- **클라우드 자동 동기화 폴더 주의**: 이 저장소를 OneDrive, iCloud Drive, Dropbox, Google Drive 같은 실시간 동기화 폴더 아래에 두면, `.gitignore`나 `.githooks/`와 무관하게 `originals/`·`for-agent/`·`career/` 파일과 `.git/` 이력이 클라우드 저장소로 자동 업로드됩니다. 민감한 원본은 동기화 대상이 아닌 로컬 디스크 경로에 보관하세요.
- **MCP 서버·외부 확장 도구 주의**: 에이전트에 연결한 외부 MCP 서버나 플러그인은 프로젝트 헌법의 외부 반출 통제와 별도로 로컬 파일이나 대화 맥락을 외부 서비스로 보낼 수 있습니다. 민감한 커리어 자료를 다룰 때는 꼭 필요한 도구만 연결해 사용하세요.
