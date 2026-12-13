# job_manager — 커리어를 기록해 두고 꺼내 쓰는 에이전트 하네스

이력서, 증명서, 프로젝트, 채용 공고 같은 자료를 에이전트에게 건네면, 이 저장소 안의 개인 위키에 근거와 함께 쌓아 둡니다. 취업이나 이직이 필요할 때 매번 처음부터 자신을 다시 설명하지 않고, 검증된 사실에서 바로 지원 재료와 면접 준비를 꺼내 쓸 수 있습니다.

- **검증 전에는 사실로 쓰지 않습니다.** 자료에서 읽은 내용은 먼저 "기재"로 두고, 증빙되거나 독립 자료와 교차 확인된 것만 사실(data)로 사용합니다.
- **사실을 지어내지 않습니다.** 근거 없는 수치 추정, 공고 키워드 억지 심기, 직함 변경, 성과 과장을 모두 날조로 금지합니다.
- **최종 작성과 제출은 사람이 합니다.** 에이전트는 근거 대조와 재료 정리를 맡으며, 로그인·지원·제출·발송은 직접 합니다.

---

## 빠른 시작 (3단계)

필요한 도구: **에이전트**(공식 지원: **Claude Code**, **Google Antigravity** / 실험 지원: **DeepSeek Harness · Strata 앱 로컬 모델**, [별도 가이드](guides/local-dsh.md)), **git**(Windows는 Git Bash 포함), **Python 3**. 별도 전역 스킬이나 추가 설정 없이 이 저장소만으로 단독 동작합니다.
- 다른 에이전틱 코딩 하네스에서는 헌법(`AGENTS.md`)·스킬(`.agents/skills/`)만으로는 이 저장소의 개인정보 보호 가드 훅이 동작하지 않습니다. 타 하네스에서 사용하려면 해당 하네스의 네이티브 훅 이벤트·입출력 규격에 이 저장소의 훅(`tools/session_guard.py`, `tools/guards/adapters.py`)을 정확히 매핑하는 선행 준비가 필요하며, 매핑을 확인하신 분은 이슈나 PR로 기여해 주시면 감사하겠습니다.

1. 이 저장소를 복제(clone)하거나 포크(fork)합니다.
2. 내려받은 폴더에서 개인 기록 유출 방지 훅을 켭니다.

   ```sh
   git config core.hooksPath .githooks
   ```

3. 그 폴더에서 에이전트를 열고 세션 시작 개인정보 보호 고지를 1회 확인한 뒤(Claude Code는 1턴 차단 후 2턴 진행, Antigravity는 첫 메시지로 첨부 없이 `확인` 입력) 자료를 건넵니다. 첫 기록 전에 에이전트가 개인 브랜치(`personal/<이름>`)를 만들고, 이후 모든 개인 기록(`career/`, `preferences/`)은 그 브랜치에만 커밋합니다.
   - 대화·첨부·읽은 로컬 파일은 연결된 LLM 프로바이더로 전송되며, 공유 범위와 사전 마스킹 책임은 전적으로 이용자 본인에게 있습니다(세션 가드 해제·마스킹 체크리스트는 [개인 기록 보관·브랜치·유출 방지](guides/privacy-and-branches.md) 참고).

---

## 목적별 가이드

지금 필요한 주제부터 열어 보세요.

| 지금 하려는 일 | 가이드 |
|---|---|
| 처음 설치하고 첫 자료를 건네고 싶다 | [처음 설정과 첫 자료 적재](guides/getting-started.md) |
| `.hwp`·`.psd`·`.doc`·`.zip` 등 문서 포맷 지원과 선택 도구가 궁금하다 | [문서 포맷 지원과 선택 외부 도구](guides/optional-tools.md) |
| 내 이력서·대화 선호가 GitHub에 실수로 올라가지 않는지 확인하고 싶다 | [개인 기록 보관·브랜치·유출 방지](guides/privacy-and-branches.md) |
| 위키 계층, 감사/열람 표면 분리, 스킬 9종의 역할과 한계가 궁금하다 | [구조와 스킬](guides/architecture-and-skills.md) |
| 버전·날짜별로 무엇이 추가·변경되었는지 보고 싶다 | [변경 이력 (패치노트)](CHANGELOG.md) |
| 이력서를 클라우드로 보내지 않고 내 PC 로컬 모델로 쓰고 싶다 (실험 · 고급) | [로컬 모델로 쓰기 — DeepSeek Harness · Strata 앱 가이드 (실험)](guides/local-dsh.md) |

---

## 면책 · 라이선스 · 출처와 크레딧

- **보안·유출 면책**: 이 저장소는 [Apache License 2.0](LICENSE) §7~§8에 따라 "있는 그대로(AS IS)" 제공됩니다. `.githooks/`와 세션 시작 개인정보 보호 가드 훅(`.claude/settings.json`, `.agents/hooks.json`, `tools/session_guard.py`)은 실수를 줄이는 보조 안전장치일 뿐 절대적인 보안 보장이 아니며, `main` 브랜치로 직접 이동해 하네스를 거치지 않고 커밋·푸시하거나 `--no-verify` 강제 실행·훅 비활성화·미지원 에이전트 사용·GitHub 웹 직접 업로드 등으로 발생한 유출은 막지 못합니다. LLM 프로바이더로의 전송 범위 결정, 사전 마스킹, 브랜치 운영 및 최종 확인 책임은 전적으로 사용자 본인에게 있습니다(자세한 한계와 마스킹 체크리스트는 [개인 기록 보관·브랜치·유출 방지](guides/privacy-and-branches.md) 참고).
- **라이선스**: 이 저장소는 [Apache License 2.0](LICENSE)으로 배포됩니다. 복제·포크·수정·재배포 시 `LICENSE` 전문과 제3자 고지([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md))를 함께 유지해야 합니다.
- **LLM Wiki 패턴**: Andrej Karpathy의 아이디어(https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)를 바탕으로 하며, `llm-wiki-maintainer`는 일반 운영 절차와 한국어 해설만 담고 원문은 링크로 연결합니다.
- **제3자 참고·각색 및 미동봉 런타임·도구 고지**: Google `elephant-goldfish-model`(Apache 2.0) 기반 각색(`career-fresh-review`), MIT 라이선스 참고 프로젝트 3종(`ResumeSkills`, `career-ops`, `resume-tailoring-skill`), 무라이선스 선행 사례(`career-harvest`, 코드·원문 미복제), 미동봉 선택 외부 도구 6종, 그리고 실행 시 사용하는 미동봉 런타임(Python 3 표준 라이브러리 PSF License v2 및 내부 서드파티 라이선스 · Git GPLv2)의 출처와 라이선스는 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)에 정리되어 있습니다.
