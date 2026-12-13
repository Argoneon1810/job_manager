# 변경 이력 (CHANGELOG)

`job_manager` 공개 하네스(`main`)의 주요 기능 추가, 변경, 수정 이력을 시간과 버전 순으로 기록합니다.
버전 표기는 [유의적 버전(SemVer 2.0.0)](https://semver.org/lang/ko/)을 따르며, 모든 항목은 `main` 브랜치의 실제 커밋을 기준으로 적습니다.

---

## [v0.3.0] - 2026-12-14

기록 글의 다른 문자 섞임 검사(`script_mix.py`), 건네받은 외부 파일 바이트 복사 도구(`copy_handoff.py`), 지문 불일치 안내 및 블록 단위 해시 개선, 그리고 Strata 앱(내장 `DSH 0.2.1-alpha.3` + `Qwen 4 35B A3B`) 실측 검증 등재와 품질·언어 혼입 고지 보강을 포함합니다.

### 추가 (Added)
- **기록 글의 다른 문자 섞임 검사 (2026-12-13)** — `4c50b61`, `c39d9e8`
  - `career-record-keeper/scripts/script_mix.py` 추가, `check_records.py` 검사 항목 11로 연동(경고). 한자·가나, 라틴 확장·키릴 문자, `U+FFFD`, 한글에 붙은 전부 소문자인 영어 낱말을 `파일:줄`과 조각으로 알린다. `career/raw/` 원문에 그대로 있는 조각은 건너뛴다.
- **건네받은 외부 파일 바이트 복사 도구 (2026-12-13)** — `2249ef0`, `537d3b6`
  - `career-record-keeper/scripts/copy_handoff.py` 추가. 바이트 복사·덮어쓰기 거부·양쪽 SHA-256 대조, 불일치 시 새 사본만 삭제, `originals/`는 자료 이름 하위 폴더 필수, 대장 지문 줄 출력.

### 변경 (Changed)
- **Strata 앱(`Qwen 4 35B A3B`) 실측 검증 등재 및 품질·언어 혼입 고지 보강 (2026-12-14)** — `ceef7b4`
  - `dsh-job-manager-adapter/SKILL.md`, `guides/local-dsh.md`, `README.md`의 실측 검증 범위에 Strata 앱(내장 `DSH 0.2.1-alpha.3`, `Manual` 모드 + `Qwen 4 35B A3B GSQ-RCO-IQ2_S`, Windows, 언어 혼입 보정 미적용 순정) 조합과 Strata 경로 안내를 추가.
  - 순정 `dsh`와 Strata 앱 공통 고지에 "동작 확인이 출력·판단 품질을 보장하지 않음"과 타 로컬 하네스 비배제 원칙을 명시하고, 모델 측 언어 혼입 보정(`Ko Gate`·`multilingual fix LoRA` 등) 별도 적용 권장 및 하네스 측 검사·부분 편집 대응 취지를 안내.
- **`career-record-keeper` §12·§16, `dsh-job-manager-adapter` §3.1·§5·§6 (2026-12-13)** — `cfbd21c`, `98854d0`
  - 외부 파일 복사를 `copy_handoff.py`로 바꾸고 읽어서 다시 쓰는 복사를 금지. 섞임을 고칠 때 파일 전체를 다시 쓰지 않고 경고에 찍힌 조각만 `edit`로 고친 뒤 재검사하도록 바꿈(적응 스킬의 "같은 파일 재편집 최대 2회" 규칙 대체).
- **`check_records.py` 원본 지문 불일치 문구 (2026-12-13)** — `5df5ea1`, `70ce5f3`
  - "원본이 바뀜"을 "대장의 지문과 파일의 지문이 다름(원본이 바뀌었거나 대장에 잘못 옮겨 적었을 수 있음)"으로 바꾸고 대장·파일 지문을 함께 보임. 지문을 대장에 한 글자 잘못 옮겨 적은 경우를 원본 변조로 오인하지 않게 함.
  - 스킬 글에 대처 규칙 추가: 대장 지문을 파일 지문으로 바꿔 적지 않는다. 이번에 새로 적고 커밋하지 않은 줄만 `--fingerprint` 출력으로 바꾸고, 커밋된 줄이면 보고하고 멈춘다(변조 검출 무력화 방지).

### 수정 (Fixed)
- **섞임 검사·복사 도구 독립 리뷰 지적 반영 (2026-12-13)** — `70ce5f3`, `5df5ea1`, `c39d9e8`, `537d3b6`, `98854d0`
  - 섞임 검사: `career/raw/`에 깨진 글자가 하나라도 있으면 기록 글의 한 글자짜리 깨진 글자 경고가 빠지던 문제, 원문 어디엔가 있는 한 글자 한자가 빠지던 문제, URL 건너뛰기가 뒤에 붙은 글(`)` 뒤, 한글 조사)까지 삼키던 문제, 코드 울타리 길이·정보 문자열을 보지 않던 문제, 같은 자리 이중 보고, 원문을 못 읽으면 검사 전체가 멈추던 문제를 고침. 원문 자체의 깨진 글자는 따로 경고.
  - 스킬 글: 경고를 받으면 먼저 원본에 같은 표기가 있는지 가려 있으면(또는 원본을 확인할 수 없으면) 고치지 않고 이유와 함께 보고하고, 없으면 조각만 고치도록 순서를 정함. "경고가 0이 될 때까지" 대신 최대 3바퀴(맞는 글자를 고치는 날조 방지). `career/raw/` 경고는 고치지 않고 알림. 이동 뒤 같은 이름 확인 안내를 되살리고, 파일을 만드는 명령을 점검 명령과 구분해 표시.
  - `copy_handoff.py`: 원본을 먼저 열고, 이 실행이 만든 사본만 지움. 읽기·자리 만들기 실패는 끝 코드 4(어느 쪽인지 밝히고 빈 폴더를 남기지 않음), 사본을 확인하거나 지우지 못해 남으면 끝 코드 5. 프로젝트 뿌리(`originals/`·`for-agent/`)가 아니거나 넣을 폴더의 대소문자가 다르면 거부.
  - `check_records.py` 지문 계산을 블록 단위로 바꿔 큰 파일도 메모리에 다 올리지 않음.

---

## [v0.2.0] - 2026-12-12

순정 DeepSeek Harness (`dsh 0.2.3-alpha.4`) 로컬 모델 실험 연동, `.pdf` 선택 외부 도구 어댑터(`pdfcraft-cli`), Windows 제한 토큰 샌드박스 임시 폴더 호환성 수정을 포함합니다. 비-`dsh` 본체 환경(`AGENTS.md`·`CLAUDE.md`·`.claude/`·`.agents/`·`.githooks/`)에는 영향을 주지 않습니다.

### 추가 (Added)
- **순정 DeepSeek Harness (`dsh 0.2.3-alpha.4`) 로컬 모델 실험 연동 및 사용자 가이드 (2026-12-12)** — `13a3d8a`, `eb17063`
  - `dsh` 전용 적응 스킬(`.dsh/skills/dsh-job-manager-adapter/SKILL.md`), 기본 오프라인 안전 패치 템플릿(`integrations/dsh/local-web.base.patch.yml`), 선택 Opt-In 무계정 공개 검색 플러그인(`integrations/dsh/local-public-search.mjs`, 분당 6회·세션당 15회 상한), 로컬 패치 생성·진단 도우미(`integrations/dsh/prepare_patch.py`, 격리 `DSH_HOME`·빈 `agentsHome`·외부 URL 차단·128K 하한 검사), 사용자 가이드(`guides/local-dsh.md`) 추가. 비-`dsh` 환경(`AGENTS.md`·`.claude/`·`.agents/`·`.githooks/`) 무변경.
- **`.pdf` 선택 외부 도구 어댑터(`pdfcraft-cli`) 추가 (2026-12-12)** — `cc7c9ba`, `eb17063`
  - `tools/format_extractors/cli_pdf.py` 추가 및 `tool_locator.py`·`registry.py`·`guides/optional-tools.md`·`THIRD_PARTY_NOTICES.md` 반영(`pdfcraft-cli` `info`/`text`/`render`, 미설치 시 설치·수동 변환 대안 안내).

### 수정 (Fixed)
- **Windows 제한 토큰 샌드박스 임시 폴더 DACL 호환성 수정 (2026-12-12)** — `978632d`
  - `tools/format_extractors/contracts.py`의 `create_extract_temp_dir`에 Windows `PermissionError` 한정 상속 DACL 폴백(`os.mkdir`) 추가(Python 3.13+ `tempfile.mkdtemp()` `mode=0o700`이 Windows `workspace-write` 샌드박스의 `tempWriteSid`를 제거해 `.docx`·`.hwpx`·`.pptx`·`.zip`·`.mht` 추출이 실패하던 문제 해결).

---

## [v0.1.0] - 2026-12-07

초기 공개 기준선(2026-12-02 ~ 2026-12-07 누적). 커리어 위키 핵심 구조, 로컬 포맷 해독·어댑터 확장, 노하우 팩, 자립형 하네스·대화 선호 경로, 세션 시작 개인정보 보호 가드, 작성 티어·4렌즈 분리 리뷰, 선택 보조·3축 외부 조사, 온보딩·사람 설명 품질 관문, 대규모 채용시장 4단 깔때기 파이프라인을 포함합니다.

### 추가 (Added)

- **대규모 채용시장 4단 깔때기 파이프라인 (2026-12-07)** — `a3c2bc7`, `32d80e7`, `0bf914d`
  - 표준 라이브러리 전용 CLI(`tools/market_pipeline.py`, `tools/market_tools/`) 추가: 3계층 외부 시장 JSON 사이드카(`career/market/`), 5축 직교 0토큰 2패스 필터, 범용 What-if 시뮬레이션, 규모 게이트별 Map-Reduce 배치 분할·응답 검증(거부 vs 강등)·MECE 병합, 선별 승격 번들(`.bundle.txt`) 및 `link-wiki` 연결.
  - `weigh-career-options` 대규모 탐색 4단계 절차, 무맥락 레드팀 프롬프트(`resources/market-redteam.md`), `career-fresh-review` 4번째 리뷰어 계약 및 단위·성능 테스트 33건 추가.
- **사람 설명 이해 되짚기·과압축 방지·독자 오독 검증 (2026-12-07)** — `e86fe09`
  - `interpret-career-record`에 초안 작성 전 이해 되짚기 관문, 과압축·임의 포괄 요약어 금지, 맥락 없는 독자 오독 점검(`resources/reader-check.md`) 추가.
- **부분 출발·위키 준비도 진단·미설명 작업물 언어화·역요청 브리핑 (2026-12-07)** — `6defc23`
  - 단기 마감 시 미전달 자산을 장기 회수 후보로 이월하는 부분 출발 규약, ①→② 전환 위키 준비도 진단, 미설명 실전 작업물 언어화 면담, 명시 위임 역요청과 일반 재촉 금지 경계, 미뤄 둔 항목 일괄 브리핑 추가.
- **선택 보조 경계 및 3축 외부 기업 조사 규약 (2026-12-07)** — `0358abe`, `05075bd`
  - 결정 대행 금지선과 투명한 선택 보조(객관 5사유 1차 소거·복구 가능·우선 검토 풀/경계선 그룹 압축) 경계 명시, 핵심 필수 스택 전무 소거 조건 정밀화, 단일 대화창 노출 양식 및 외부 3축 조사(공식·객관 지표·직원/커뮤니티 평가)·자사 기재 단독 경고 게이트 도입.
- **외부 포맷 해독 도구 사용자 정의 어댑터 확장 (2026-12-07)** — `aeefa74`, `c2d1b3b`
  - 저장소 외부 로컬 JSON 설정(`extractors.json`)으로 사용자 정의 CLI 포맷 어댑터를 `prepend`/`append`/`replace` 체인으로 결합할 수 있는 확장 계약과 스트리밍 상한·경로 경계 방어 추가.
- **작성 티어 격리·실제 제출 스냅샷·4렌즈 분리 리뷰 (2026-12-07)** — `568f05a`
  - 대장(`P`) `작성 티어` 계보(되먹임 오염 방지), 구판 기준선(`schema-baseline.md`), 실제 제출 문안 스냅샷(`submitted.md`), `tailor-application` 4렌즈 분리 리뷰(`resources/external-reader.md`) 도입.
- **세션 시작 개인정보 보호 가드 훅 및 마스킹 가이드 (2026-12-07)** — `ad8bfae`, `fdacf79`, `79cae1d`, `65348ff`
  - Claude Code(`.claude/settings.json`)와 Google Antigravity(`.agents/hooks.json`)에서 세션 첫 1회 LLM 전송·사전 마스킹 책임을 확인하는 네이티브 가드(`tools/session_guard.py`, `tools/guards/`)와 로컬 위험 설정(`.job-manager.risk.json`)·타 하네스 매핑 기여 안내 추가.
- **공개 하네스 자립화·대화 선호 경로(`preferences/`)·감사/열람 표면 분리 (2026-12-06)** — `4dafff4`, `a580965`, `6e84b00`, `f63cfc2`
  - 전역 스킬스택 암묵 의존 제거, 개인 대화·전달 선호 경로(`preferences/communication.md`) 및 `.githooks/` 유출 차단, 헌법 읽기 계약·투영경 3단 고리, 감사 파일과 사용자 열람 문서의 근거 표기 분리.
- **목적별 가이드 4종 및 Apache 2.0 라이선스·제3자 고지 (2026-12-06)** — `60acc27`, `814ed15`, `8ad76bf`, `44692de`, `c68726f`, `db40f36`
  - `LICENSE`(Apache 2.0), `THIRD_PARTY_NOTICES.md`, `guides/` 4파일(`getting-started.md`, `optional-tools.md`, `privacy-and-branches.md`, `architecture-and-skills.md`) 분리 및 `README.md` 경량화.
- **개인 노하우 팩 작성 스킬 (`build-knowhow-pack`) (2026-12-06)** — `c992794`, `a72736d`
  - 비공개 취업특강·작성 가이드를 개인 브랜치 전용 2파일 노하우 팩(`career/knowhow/`)으로 가공·적용하는 스킬과 2패스 결합 규약 추가.
- **로컬 특수 포맷 해독 툴 계층 (`tools/extract_source.py`) (2026-12-03)** — `09590dd`, `50dc459`, `1bef894`, `26b9405`, `67baa6b`, `5b452e3`, `5ba3d9f`
  - `.hwpx`·`.docx`·`.pptx`·`.zip`·`.mht` 표준 라이브러리 내장 추출과 `.hwp`·`.psd`·`.doc` 선택 외부 CLI 연동, 격리 임시 경로 추출·정리, 보조 메타파일 필터 추가.
- **초기 커리어 위키 하네스 기반 (`AGENTS.md`/`CLAUDE.md`, 스킬 8종, `.githooks/`) (2026-12-02)** — `11f05df` ~ `9a3f953`
  - 4계층 단방향 위키 구조(`originals/`·`raw/` → `sources/`·`me/`·`things/` → `synthesis/` → `tailored/`), 핵심 스킬 5종(`career-record-keeper`, `interpret-career-record`, `tailor-application`, `prepare-interview`, `weigh-career-options`) + 독립 사본 3종(`commit-changes`, `career-fresh-review`, `llm-wiki-maintainer`), `check_records.py`, 공개/개인 브랜치 분리 훅(`.githooks/`) 구축.

### 변경 및 정비 (Changed)

- **전역 패치노트 신설 및 제작 문서 경로 정비 (2026-12-07)**
  - 루트 `CHANGELOG.md` 신설, `README.md` 안내 연결, 헌법(`AGENTS.md`/`CLAUDE.md`) 및 `check_records.py`의 개인 제작 문서 참조 경로를 `docs/specs/`·`docs/backlog/`·`docs/archive/` 체계로 정리.
