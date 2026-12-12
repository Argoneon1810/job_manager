# 구조와 스킬 (`guides/architecture-and-skills.md`)

> [← 대문 (`README.md`)](../README.md) · [처음 설정](getting-started.md) · [포맷과 선택 도구](optional-tools.md) · [개인 기록·브랜치 보안](privacy-and-branches.md) · [로컬 모델·dsh (실험)](local-dsh.md)

이 문서는 `job_manager`가 커리어 기록을 다루는 계층 구조, 감사 층과 사용자 열람 표면의 분리 방식, 그리고 9개 프로젝트 스킬의 역할을 설명합니다. 세부 규칙(프로젝트 헌법)은 저장소 루트의 [`AGENTS.md`](../AGENTS.md)(=`CLAUDE.md`)에 있습니다.

---

## 1. 단방향 데이터 계층과 두 경로

`job_manager`는 **"이 사람에 대해 쓰기(`career/`)"**와 **"이 사람과 대화·전달하기(`preferences/`)"** 두 경로를 물리적으로 분리합니다. `career/` 안의 데이터는 위에서 아래로만 흐르며, 아래 층의 지원 글은 사용자가 "실제로 제출했다"고 밝히며 건넬 때만 원본으로 다시 읽습니다.

```mermaid
flowchart TD
  subgraph WRITE["쓰기 경로 — 커리어 위키 (career/)"]
    RAW["originals/ · career/raw/ — 원본 (수정 금지)"]
    REC["sources/ · me/ · things/ — 대장 · 나에 관한 기재 · 외부 사실"]
    SYN["synthesis/ (information) — 회사 무관 사람 설명"]
    KH["knowhow/ (선택) — 개인 비공개 작성 노하우 팩"]
    AUD["tailored/(지원할 곳)/ 감사 층 — match · comprehension · report"]
    DEC["tailored/decisions/ — 후보 · 제안 · 진로 비교"]
    RAW --> REC
    REC --> SYN
    REC --> KH
    SYN --> AUD
    KH --> AUD
    REC --> DEC
  end

  subgraph PREF["대화·전달 경로 (preferences/)"]
    COMM["preferences/communication.md — 보고 · 열람 선호 (개인 브랜치 전용)"]
  end

  AUD --> SURF["사용자 열람 표면 — materials.md 본문(추적 코드 분리 + 하단 근거 표) · 대화창 보고"]
  COMM --> SURF
```

- **data → information → comprehension**:
  - **data**: 증빙되거나 독립 자료와 교차 확인(`증빙됨`·`들어맞음`)된 사실. 대장(`sources/P`)의 `작성 티어` 5종으로 AI 개입·미확인 비독립 출처를 격리해 되먹임 오염을 기계 차단하며, 기존 위키는 선택 파일 `career/schema-baseline.md`(정수 기준선)로 구판 `P`의 기능을 유지하면서 신규 `P`부터 엄격 강제하고 점진 이행할 수 있습니다.
  - **information**: 특정 회사·직무를 전제하지 않고 여러 data를 연결해 사람을 설명한 글(사용자 확인 필수).
  - **comprehension**: 특정 회사의 인재상과 직무에 맞춰 사용자를 재서술한 글(배경 자료·확인된 information·이번 작성 지시 세 가지가 모두 갖춰졌을 때만 작성 잠금 해제). 실제 제출이 끝난 최종 문안은 해당 건 면접·상담 준비 전용 선택 스냅샷 `tailored/<지원할 곳>/submitted.md`로 보관할 수 있으며, 상위 위키 역류와 타사 재사용을 금지합니다.

---

## 2. 감사 층과 사용자 열람 표면의 분리

근거 추적과 읽기 편함을 함께 지키기 위해 산출물을 두 표면으로 나눕니다.

| 구분 | 대상 | 근거 표기 방식 |
|---|---|---|
| **감사 층** | `career/{sources,me,things,synthesis}/`, `tailored/<지원할 곳>/{match.md, comprehension.md, report.md}`, `interview.md` | 문장·항목마다 `P/D/W/I` 번호를 인라인으로 유지해 기계 검사(`check_records.py`)와 사후 검증을 보장(`report.md`에 `## 4렌즈 분리 리뷰 요약` 포함) |
| **열람 표면 (파일)** | `tailored/<지원할 곳>/materials.md` (및 허용된 초안·문안), 선택 스냅샷 `submitted.md` | `materials.md`는 지원 화면 옆에서 바로 읽을 수 있도록 본문 무번호 + 파일 하단 `## 근거 대조 (감사 참조)` 표로 연결하고 4렌즈 분리 리뷰를 통과시킨다. `submitted.md`는 필수 머리말 6개 아래 `## 제출 문안 원문`에 실제 제출 원문만 보관한다 |
| **열람 표면 (대화창)** | 커리어·지원 스킬의 단계 보고·초안 확인·모의 면접·비교 보고 | 앞머리에서 내부 번호·스킬 조항 번호·작업 파일 나열을 걷어내고, 지금 볼 핵심 파일과 결정할 것 중심으로 전달(사용자가 감사 내역을 직접 요청하거나 기록 점검 오류·미이행 대조 인용 안내 시 예외) |

---

## 3. 스킬 9종 구성

커리어 관리 영역(①②), 입사 지원 영역(③④⑤), 개인 비공개 노하우 가공 영역(⑥) 6종과 저장소 단독 동작을 위한 자립 사본 스킬 3종을 포함합니다.

| 구분 | 스킬 | 담당 역할 | 기록 폴더 |
|---|---|---|---|
| ① 쌓기 | `career-record-keeper` | 자료 적재, 단기 마감 부분 출발 시 장기 회수 후보 분리 기록, 대규모 스캐닝 `.bundle.txt` 정식 승격 및 `link-wiki` 연결, `작성 티어`·구판 기준선 관리, 사실 점검, 위키 무결성 점검(`check_records.py`) | `career/{raw,sources,me,things}/` |
| ② 이해하기 | `interpret-career-record` | ①→② 위키 준비도 진단·주제별 선행 배치 점검, 초안 전 이해 되짚기·과압축 방지 분리, 사람 설명(information) 작성·2갈래 무맥락 검증(`claim-tracer` + 선택 `reader-check`), 경험 발굴·미설명 실전 작업물 언어화 면담, 미뤄 둔 항목 브리핑 | `career/synthesis/` |
| ③ 지원 글 | `tailor-application` | 공고별 매칭, comprehension, `materials.md` 작성, 4렌즈 분리 리뷰(A 사실→B 외부 독자→C 양식·노하우→D 문체), 선택 `submitted.md` 보관 | `career/tailored/<지원할 곳>/` |
| ④ 면접 준비 | `prepare-interview` | 실제 제출본(`originals/`·`submitted.md` 우선순위)·배경 기반 예상 질문, 답변 재료, 모의 연습, 역질문 | `career/tailored/<지원할 곳>/` |
| ⑤ 고르고 정하기 | `weigh-career-options` | 3축 외부 기업 조사(자사 기재 단독·부분 충족 경고), 선택 보조(투명 1차 소거·우선 검토 풀/트레이드오프 병치), 대규모 4단 깔때기(`career/market/` 0토큰 2패스 필터·What-if·1D/2D Map-Reduce·무맥락 레드팀), 제안 비교·처우 협상·진로 탐색·회고 | `career/tailored/decisions/` (`career/market/` 스캐닝) |
| ⑥ 노하우 팩 | `build-knowhow-pack` | 비공개·출처불명 자료를 개인 노하우 팩(`write.md`·`check.md`)으로 가공 | `career/knowhow/` |
| 자립 사본 | `commit-changes` | 커밋 메시지 형식·SemVer 점검(`check_commit_msg.py`) | — |
| 자립 사본 | `career-fresh-review` | ②·③·⑤의 1회차 무맥락 검증(말마디 대조 `claim-tracer.md` · 사람 설명 독자 오독 `reader-check.md` · 렌즈 B 외부 독자 `external-reader.md` · 대규모 후보 비교 레드팀 `market-redteam.md`) 규약 | — |
| 자립 사본 | `llm-wiki-maintainer` | Karpathy "LLM Wiki" 패턴의 일반 운영 절차(원문 링크 분리) | — |

- **두 벌 동기화 및 지원 범위**: Claude Code(`.claude/skills/`)와 개방형 규약 경로(`.agents/skills/`)에 동일한 사본을 유지합니다. 스킬을 고칠 때는 `.claude/skills/`를 기준으로 수정한 뒤 `.agents/skills/`와 일치시킵니다. 세션 시작 개인정보 보호·자가 보호 훅이 검증된 **공식 지원 범위는 Claude Code와 Google Antigravity 2종**이며, 로컬 모델 전용 **실험 연동**으로 순정 DeepSeek Harness 전용 적응 스킬(`.dsh/skills/dsh-job-manager-adapter/`)과 격리 패치 자산(`integrations/dsh/`)을 별도 제공합니다(비-`dsh` 환경 무영향, 상세: [로컬 모델·dsh 가이드](local-dsh.md)). 다른 에이전틱 코딩 하네스의 네이티브 훅 매핑 기여도 환영합니다.
- **단독 동작 · 전역 환경 병행**: 별도 전역 웹 검색·작업 관리 스킬이 없어도 프로젝트 헌법 `### 4.1` 공통 4대 안전선과 각 스킬의 탐색 상한만으로 자립 동작합니다. 사용자의 전역 스킬이나 전역 헌법이 함께 있는 환경에서는 충돌 없이 병행하며, 규칙이 부딪히면 더 엄격한 안전 규칙을 적용하고 알립니다.
- **공용 도구 및 세션 가드 계층 (`tools/`, `.claude/settings.json`, `.agents/hooks.json`)**: `tools/extract_source.py` + `tools/format_extractors/`가 특수 문서 포맷 해독을, `tools/session_guard.py` + `tools/guards/`(`contracts`, `config`, `state`, `path_guard`, `policy`, `adapters`)가 Claude Code(`.claude/settings.json`)·Google Antigravity(`.agents/hooks.json`)의 세션 시작 개인정보 보호 가드와 로컬 고위험 설정(`.job-manager.risk.json`)·훅 코드 자가 보호를, `tools/market_pipeline.py` + `tools/market_tools/`(`contracts`, `entity_store`, `filter_engine`, `map_reduce`, 데이터 프리셋 `scales_preset.json`·`key_aliases.json`)가 대규모 채용시장 0토큰 2패스 필터·범용 What-if·1D/2D 배치 슬라이스·Map 응답 검증 병합·승격 초안 번들 내보내기를 맡습니다(전부 Python 3 표준 라이브러리 전용).
- **권위 우선순위 (6단계 단일 사슬)**: `프로젝트 헌법(§1~§4.1) > 공개 스킬 불변 안전장치 > 지원처 전용 things/(지원 방법) > 개인 범용 노하우 팩(career/knowhow/) > 대화·전달 선호(preferences/communication.md) > 공개 스킬의 순수 기본 작성 관행`.

---

## 4. 알려진 한계와 향후 방향

- **Notion 직접 수집 미포함**: 읽기 전용 Notion 수집은 별도 도구 완성 뒤 통합 예정입니다(현재는 `Markdown & CSV` 내보내기 `.zip`으로 처리).
- **사용자 정의 외부 포맷 어댑터 (`extractors.json`)**: 기본 내장 6종과 선택 외부 도구 6종 외에, 저장소 밖 로컬 설정(`JOB_MANAGER_EXTRACTORS_CONFIG` 또는 `~/.config/job-manager/extractors.json`)으로 사용자 CLI를 `prepend`/`append`/`replace` 결합하거나 신규 확장자를 추가할 수 있습니다([포맷과 선택 도구](optional-tools.md) §4).
- **라이선스 및 제3자 고지**: 이 저장소는 [Apache License 2.0](../LICENSE)이며, 참고 프로젝트·각색 출처·선택 외부 도구 라이선스는 [`THIRD_PARTY_NOTICES.md`](../THIRD_PARTY_NOTICES.md)에 모두 정리되어 있습니다.
