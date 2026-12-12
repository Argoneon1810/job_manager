# DeepSeek Harness (`dsh`) 로컬 모델 연동 (실험)

이 폴더는 개인정보를 클라우드 LLM으로 보내지 않고 로컬 오픈웨이트 모델 + 순정 **DeepSeek Harness (`dsh`)**로 `job_manager`를 써 보고 싶은 사용자를 위한 **선택·실험용** 연동 자산을 모아 둔 곳입니다.

> **주의 — 검증 범위와 한계**
> - 실측 검증 조합: **DeepSeek Harness `0.2.3-alpha.4` + `Qwen 3.8 Flash Next 120B (IQ3-XXS)` (128K 컨텍스트 튜닝, Windows)** 단일 조합.
> - 모든 오픈웨이트 모델·양자화·설정에서 동일한 동작을 장담할 수 없으며, `dsh` 업데이트나 외부 검색 페이지 구조 변경에 의해 언제든 깨질 수 있습니다.
> - 이 폴더와 `.dsh/skills/`는 `dsh` 실행 시에만 쓰이며, **Claude Code·Google Antigravity·일반 git 환경에는 아무런 영향을 주지 않습니다.**

## 구성 파일

| 파일 | 역할 |
|---|---|
| `prepare_patch.py` | 로컬 패치 생성·환경 진단 도우미(Python 3 표준 라이브러리 전용). 저장소 밖 `~/.config/job-manager/dsh/`에 격리 `DSH_HOME`·빈 `empty-agents/`·패치 1개만 생성하고 실행·삭제 명령을 출력(전역 `~/.dsh` 무수정, 자동 실행·패키지 설치 없음) |
| `local-web.base.patch.yml` | 기본 오프라인 안전 패치 템플릿(텔레메트리·DeepSeek API 20종 차단, 128K·스킬·압축 튜닝, `approval: ask` 유지, `search: false` 기본 OFF) |
| `local-public-search.mjs` | 선택 Opt-In 무계정 공개 검색 플러그인(네이버 웹 + 구글 뉴스 RSS + Bing RSS, 0-의존성, 분당 6회·세션당 15쿼리 상한, 소규모 1~3곳 단건 확인용) |

자세한 대상 판별, 데이터 흐름 투명표, 실행·검증·복구 절차는 [**로컬 모델로 쓰기 — DeepSeek Harness 가이드 (실험)**](../../guides/local-dsh.md)를 먼저 읽어 주세요.
