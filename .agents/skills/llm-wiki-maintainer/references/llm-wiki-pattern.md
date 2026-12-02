# LLM Wiki 패턴은 무엇인가

Andrej Karpathy의 글 "LLM Wiki"(원문: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)가 서술하는 패턴을 한국어로 풀어 쓴 해설이다. 패턴과 아이디어는 그의 것이며, 이 문서는 원문을 읽고 정리한 해설이다.

- **원문이 기준이다.** "패턴이 원래 무엇이라고 했나"에 대해 이 해설과 원문이 다르면 원문이 맞다.
- 따옴표 안의 영어는 원문 그대로의 인용이며, 괄호 안은 원문의 절 제목이다. 따옴표가 없는 문장은 해설이다.
- 이 해설은 작업 절차를 규정하지 않는다. 구체 절차는 `../SKILL.md`와 해당 위키의 스키마에 있다.
- 패턴의 실효성은 이 해설이 단정하지 않는다. 원문에 적힌 효과와 규모는 저자의 경험담이다.

## 1. 한 문장 요약

질문이 들어올 때마다 원본 자료를 매번 다시 검색하는 대신, LLM이 자료와 사람 사이에 **지속적으로 축적되는 위키**를 점진적으로 구축하고 관리하게 하는 방식이다.

## 2. 무엇을 바꾸려는가 (The core idea)

| 구분 | 기존 방식 (RAG) | LLM Wiki 패턴 |
|---|---|---|
| 자료가 들어오면 | 나중에 검색할 수 있게 색인한다 | 읽고 핵심을 추출해 기존 위키 문서에 통합한다 |
| 질문이 들어오면 | 관련 조각을 검색해 그때그때 이어 붙인다 | 이미 연결·정리된 위키 문서를 읽는다 |
| 축적 여부 | "There's no accumulation." | "the wiki is a persistent, compounding artifact." |

핵심은 이 문장이다: "The knowledge is compiled once and then *kept current*, not re-derived on every query."

통합의 구체적 내용도 적혀 있다: "updating entity pages, revising topic summaries, noting where new data contradicts old claims, strengthening or challenging the evolving synthesis". 즉 새 자료는 문서를 **추가**하는 데 그치지 않고 기존 문서를 **갱신**하며, 상충하는 내용을 **드러낸다**.

## 3. 역할 분담 (The core idea, Why this works)

- 사람: "The human's job is to curate sources, direct the analysis, ask good questions, and think about what it all means."
- LLM: "The LLM's job is everything else." 요약, 상호 연결, 정리, 장부 관리 같은 유지보수 작업 전반이다.
- 위키 문서를 작성하고 관리하는 주체는 LLM이다: "You never (or rarely) write the wiki yourself — the LLM writes and maintains all of it."

이 방식이 유지되는 이유에 대한 저자의 설명: 사람이 위키를 포기하는 이유는 유지보수 부담이 얻는 가치보다 빨리 커지기 때문이며("Humans abandon wikis because the maintenance burden grows faster than the value."), 그 부담을 LLM이 맡으면 위키가 지속된다는 것이다.

## 4. 세 계층 구조 (Architecture)

```text
원본 (raw sources)      사람이 선별해 모은 자료. LLM은 읽기만 한다
      │ 읽는다
      ▼
위키 (the wiki)         LLM이 작성·유지하는 마크다운 문서들. 사람은 읽는다
      ▲
      │ 작성·운영 규칙을 정한다
스키마 (the schema)     CLAUDE.md나 AGENTS.md 같은 규칙 문서. 사람과 LLM이 함께 다듬는다
```

| 계층 | 원문의 표현 | 해설 |
|---|---|---|
| 원본 | "These are immutable — the LLM reads from them but never modifies them. This is your source of truth." | 사실 여부를 검증할 때 돌아가는 기준점이다. 위키 문서가 아니라 원본이 기준이다 |
| 위키 | "The LLM owns this layer entirely." | 문서를 생성하고, 새 자료가 오면 갱신하며, 상호 링크와 일관성을 유지한다 |
| 스키마 | "it's what makes the LLM a disciplined wiki maintainer rather than a generic chatbot" | 폴더 구조, 관례, 작업 순서를 정의한다. 원문은 이를 "the key configuration file"이라 부른다 |

스키마는 처음부터 완성되지 않는다: "You and the LLM co-evolve this over time as you figure out what works for your domain."

## 5. 문서의 종류 (Architecture)

원문이 예시하는 유형은 다음과 같다: "Summaries, entity pages, concept pages, comparisons, an overview, a synthesis."

- 문서 유형만 열거했을 뿐 개별 양식, 길이, 폴더 구조, 명명 규칙은 규정하지 않았다.
- 요약(summary)은 자료별 요약 문서, 개체(entity)는 사람·기관·도구 등 고유명사별 문서, 개념(concept)은 아이디어·주제별 문서로 해석할 수 있다. **이 구분은 해설이며 원문은 엄밀히 정의하지 않는다.**

## 6. 세 가지 핵심 작업 (Operations)

**입력 (Ingest).** 새 자료를 원본 폴더에 두고 LLM에게 처리를 맡긴다. 원문이 드는 흐름 예시: "the LLM reads the source, discusses key takeaways with you, writes a summary page in the wiki, updates the index, updates relevant entity and concept pages across the wiki, and appends an entry to the log."

- 자료 하나가 여러 문서를 갱신한다: "A single source might touch 10-15 wiki pages."
- 하나씩 확인하며 넣는 것은 저자의 선호일 뿐, 여러 자료를 일괄 입력해도 된다: "But you could also batch-ingest many sources at once with less supervision."

**질의 (Query).** 관련 문서를 찾아 읽고 출처를 밝혀 답한다. 답변 형식은 질문에 따라 달라진다. 원문이 강조하는 점은 좋은 답변도 위키에 다시 축적된다는 것이다: "good answers can be filed back into the wiki as new pages."

**점검 (Lint).** 주기적으로 위키의 건전성을 확인한다. 원문이 드는 점검 항목:

- "contradictions between pages" (문서 간 모순)
- "stale claims that newer sources have superseded" (새 자료로 대체된 낡은 주장)
- "orphan pages with no inbound links" (유입 링크가 없는 고립 문서)
- "important concepts mentioned but lacking their own page" (언급되지만 전용 문서가 없는 주요 개념)
- "missing cross-references" (누락된 상호 링크)
- "data gaps that could be filled with a web search" (웹 검색으로 보충 가능한 정보 공백)

## 7. 두 개의 핵심 파일 (Indexing and logging)

| 항목 | `index.md` (색인) | `log.md` (작업 로그) |
|---|---|---|
| 정렬 기준 | 내용 기준. "It's a catalog of everything in the wiki" | 시간순. "It's an append-only record of what happened and when" |
| 담는 내용 | 문서별 링크와 한 줄 요약 (범주별 정리) | 입력·질의·점검 작업 이력 |
| 갱신 시점 | "The LLM updates it on every ingest." | 작업이 발생할 때마다 끝에 추가 |
| 용도 | 질의가 들어오면 먼저 읽고 필요한 문서로 이동 | 최근 어떤 작업이 있었는지 파악 |

- 색인만으로 감당되는 규모에 대한 저자의 경험치: "This works surprisingly well at moderate scale (~100 sources, ~hundreds of pages)".
- 작업 로그의 제목 형식을 통일하면 간단한 명령줄 도구로 파싱할 수 있다. 원문 예시: `## [2026-04-02] ingest | Article Title`

## 8. 선택 도구와 활용 요령 (Optional: CLI tools, Tips and tricks)

- 규모가 커지면 별도 검색 도구가 필요하다: "at small scale the index file is enough, but as the wiki grows you want proper search." 원문은 `qmd`를 예로 들며 간단한 도구를 직접 만들어도 된다고 한다.
- Obsidian Web Clipper, 이미지 로컬 저장, 그래프 뷰, Marp, Dataview는 활용 요령일 뿐 패턴의 필수 구성 요소가 아니다.
- 위키의 본질은 마크다운 파일의 git 저장소다: "The wiki is just a git repo of markdown files."

## 9. 원문이 정하지 않은 범위 (Note)

"This document is intentionally abstract. It describes the idea, not a specific implementation." 폴더 구조, 스키마 관례, 문서 양식, 도구는 각자 다르며 "Everything mentioned above is optional and modular — pick what's useful, ignore what isn't."라고 밝힌다.

따라서 **"이 위키가 정말 LLM Wiki 패턴을 따르는가"라는 질문의 대부분은 이 절로 해소된다.** 폴더명, 언어, 문서 길이, 문서당 사실 개수는 원문이 정하지 않았으므로, 원문에 없는 규칙을 들어 패턴 위반이라 지적하는 것은 잘못이다.

## 10. 이 패턴이 규정하지 않는 영역

아래 사항은 원문에 답이 없으므로 필요하면 해당 위키의 스키마에서 정한다.

- 위키 문서에 오류가 생겼을 때 탐지하고 되돌리는 절차(원문은 git 저장소라는 점까지만 언급)
- 모순을 발견했을 때 어느 주장을 남길 것인가
- 위키 본문에 원본의 어느 수준까지 출처를 표기할 것인가("with citations"는 질의 답변에 대한 표현)
- 개인정보나 타인의 자료를 다루는 보안 규칙
- 여러 사람이나 여러 에이전트가 동시에 작업할 때의 충돌 방지 규칙
- 자료 입력이 중간에 끊겼을 때 복구·재개하는 절차
