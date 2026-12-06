# 개인 기록 보관·브랜치·유출 방지 (`guides/privacy-and-branches.md`)

> [← 대문 (`README.md`)](../README.md) · [처음 설정](getting-started.md) · [포맷과 선택 도구](optional-tools.md) · [구조와 스킬](architecture-and-skills.md)

이 저장소는 공개할 수 있는 하네스 본체와 개인 커리어 기록을 **브랜치와 git 훅**으로 분리해 관리합니다. 이 문서는 어떤 파일이 어디에 저장되고, 실수로 외부에 새는 일을 어떻게 막는지 설명합니다.

---

## 1. 브랜치와 폴더별 보관 위치

| 구분 | 포함되는 파일 | 원격 푸시 | 비고 |
|---|---|---|---|
| `main` (공유용 브랜치) | 하네스 본체(`AGENTS.md`, `CLAUDE.md`, `.claude/skills/`, `.agents/skills/`, `tools/`, `guides/`, `.githooks/`, `README.md`, `LICENSE`, `THIRD_PARTY_NOTICES.md`, 빈 폴더 `.gitkeep`) | 가능 | 개인 기록·대화 선호 없음 |
| `personal/<이름>` (개인 브랜치) | `main` 내용 + 개인 커리어 위키(`career/`, 개인 노하우 팩 `career/knowhow/` 포함) + 대화·전달 선호(`preferences/communication.md`) | **git 훅이 차단** | 로컬 전용. 원격 어디에도 푸시하지 않음 |
| 커밋 제외 폴더 (로컬 디스크 전용) | `originals/`, `for-agent/`, `legacy/` | `.gitignore` 무시 · 공개 브랜치 커밋 및 모든 원격 푸시 훅 차단 | `personal/*`에서 `git add -f` 강제 커밋은 훅이 막지 않으므로 강제 추가하지 말 것. 원격에 올라가지 않으니 **원본 백업은 직접 관리** |

- `career/`와 `preferences/`는 `.gitignore`에 등록되어 `git add .` 실수로 섞이지 않습니다. 개인 브랜치에서만 에이전트가 경로를 지정해 `git add -f`로 추적합니다.
- 비공개 취업특강·내부 교육자료·출처 불명 작성 가이드는 `career/things/`에 적재한 뒤 `build-knowhow-pack`으로 개인 브랜치 전용 `career/knowhow/` 노하우 팩으로 가공해 쓸 수 있습니다. 이 노하우 팩은 `main`에 승격하거나 수동 발췌 복붙하지 않습니다.

---

## 2. `.githooks/`가 차단하는 4가지

훅을 켜 두면(`git config core.hooksPath .githooks`) 아래 4가지를 자동으로 막습니다.

1. **`main` 등 `personal/*` 외 브랜치 커밋 차단 (`pre-commit`)**: `career/`, `preferences/`, `originals/`, `for-agent/`, `legacy/`, `docs/`, `.agents/overrides/` 파일의 커밋 차단(빈 폴더 유지용 `.gitkeep`만 예외).
2. **`main` 등에 개인 브랜치 병합 커밋 차단 (`pre-merge-commit`)**: 개인 기록이 담긴 `personal/*` 브랜치를 공유 브랜치로 합치는 병합 커밋 차단(Git 특성상 Fast-Forward 병합 시에는 `pre-merge-commit`이 호출되지 않으며, 이후 `pre-push`가 이력 전체를 검사해 원격 푸시를 차단).
3. **개인 브랜치 및 개인 기록 이력 푸시 차단 (`pre-push`)**: `personal/*` 브랜치 자체와, 브랜치 이름을 바꾸더라도 이력에 개인 경로 파일이 포함된 푸시 모두 차단.
4. **민감 패턴 차단 (`pre-commit`)**: 공개 대상 파일에 전화번호·주민등록번호·일반 이메일 형식이 들어가면 차단(`noreply` 주소 등 예외 처리).

### 2.1 보안 한계와 면책 조항

`.githooks/`는 실수로 개인 기록이 공개 브랜치나 원격 저장소에 올라가는 일을 줄이기 위한 **보조 안전장치(best-effort)**이며, 모든 유출 경로를 기술적으로 원천 차단할 수 없습니다. 아래 경우에는 훅이 동작하지 않거나 유출을 막지 못합니다.

- `git config core.hooksPath .githooks`가 꺼져 있거나 훅 파일이 수정·삭제된 경우
- `git commit --no-verify`, `git push --no-verify`처럼 훅 검사를 건너뛰는 강제 명령을 실행한 경우
- 하네스를 거치지 않고 사용자가 직접 `main` 등 공유 브랜치로 이동해 개인정보 파일을 강제 추가·커밋·푸시하거나, GitHub 웹 UI·외부 Git GUI 클라이언트로 직접 업로드·편집한 경우
- 민감 패턴 정규식(전화번호·주민등록번호·이메일)에 걸리지 않는 일반 서술형 개인정보(실명, 상세 주소, 학력·경력, 사진 파일 등)를 공개 대상 파일에 직접 기재한 경우

본 저장소는 [Apache License 2.0](../LICENSE) §7(무보증)·§8(책임 제한)에 따라 **"있는 그대로(AS IS)"** 제공됩니다. 브랜치 관리, 커밋·푸시 전 최종 확인, 개인정보 보호 및 유출 방지에 대한 최종 책임은 전적으로 사용자 본인에게 있으며, 제작자와 기여자는 훅 우회·오사용·미활성 등으로 발생한 유출이나 손해에 대해 책임을 지지 않습니다.

훅이 정상 동작하는지는 임시 저장소에서 18개 시나리오로 언제든 검증할 수 있습니다.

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
