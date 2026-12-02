# LLM Wiki 패턴은 무엇인가

Andrej Karpathy의 글 "LLM Wiki"(원문: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f)가 서술하는 패턴을 우리말로 풀어 쓴 해설이다. 패턴과 아이디어는 그의 것이고, 이 해설은 그것을 읽은 사람이 쓴 풀이다.

- **원문이 기준이다.** "패턴이 원래 무엇이라고 했나"에 대해 이 해설과 원문이 다르면 원문이 맞다.
- 따옴표 안의 영어는 원문의 글자 그대로이고, 괄호 안은 원문의 절 이름이다. 따옴표가 없는 문장은 풀이다.
- 이 해설은 무엇을 해야 하는지를 정하지 않는다. 그것은 `../SKILL.md`와 그 위키의 스키마에 있다.
- 패턴이 실제로 얼마나 쓸모 있는지는 이 해설이 말하지 않는다. 원문에 적힌 효과와 규모는 글쓴이의 말이다.

## 1. 한 문장으로

자료를 물을 때마다 다시 뒤지는 대신, LLM이 자료와 사람 사이에 **계속 남는 위키**를 조금씩 쌓고 돌보게 하는 방법이다.

## 2. 무엇을 바꾸려는가 (The core idea)

| | 흔한 방식 (RAG) | 이 패턴 |
|---|---|---|
| 자료가 오면 | 나중에 찾으려고 색인한다 | 읽고, 중요한 것을 뽑고, 이미 있는 위키에 합친다 |
| 물음이 오면 | 조각을 찾아 그때 이어 붙인다 | 이미 이어져 있는 쪽을 읽는다 |
| 쌓이는 것 | "There's no accumulation." | "the wiki is a persistent, compounding artifact." |

핵심은 이 문장이다: "The knowledge is compiled once and then *kept current*, not re-derived on every query."

합친다는 것의 내용도 적혀 있다: "updating entity pages, revising topic summaries, noting where new data contradicts old claims, strengthening or challenging the evolving synthesis". 곧 새 자료는 쪽을 **더하는** 것에 그치지 않고 있던 쪽을 **고치고**, 부딪히는 것을 **드러낸다**.

## 3. 누가 무엇을 하는가 (The core idea, Why this works)

- 사람: "The human's job is to curate sources, direct the analysis, ask good questions, and think about what it all means."
- LLM: "The LLM's job is everything else." 요약, 서로 잇기, 정리, 장부 같은 일이다.
- 글을 쓰는 쪽은 LLM이다: "You never (or rarely) write the wiki yourself — the LLM writes and maintains all of it."

왜 되는가에 대한 글쓴이의 설명: 사람이 위키를 그만두는 까닭은 돌보는 부담이 쓸모보다 빨리 커지기 때문이고("Humans abandon wikis because the maintenance burden grows faster than the value."), 그 부담을 LLM이 맡으면 남는다는 것이다.

## 4. 세 층 (Architecture)

```text
원본 (raw sources)      사람이 골라 모은 자료. LLM은 읽기만 한다
      │ 읽는다
      ▼
위키 (the wiki)         LLM이 쓰고 돌보는 마크다운 쪽들. 사람은 읽는다
      ▲
      │ 어떻게 쓰고 돌볼지 정한다
스키마 (the schema)     CLAUDE.md나 AGENTS.md 같은 규칙 글. 사람과 LLM이 함께 키운다
```

| 층 | 원문의 말 | 풀이 |
|---|---|---|
| 원본 | "These are immutable — the LLM reads from them but never modifies them. This is your source of truth." | 사실 여부를 따질 때 돌아가는 곳이다. 위키의 글이 아니라 원본이다 |
| 위키 | "The LLM owns this layer entirely." | 쪽을 만들고, 자료가 오면 고치고, 서로 잇고, 앞뒤를 맞춘다 |
| 스키마 | "it's what makes the LLM a disciplined wiki maintainer rather than a generic chatbot" | 폴더, 관례, 일의 순서를 정한다. 원문은 이것을 "the key configuration file"이라고 부른다 |

스키마는 한 번에 정해지지 않는다: "You and the LLM co-evolve this over time as you figure out what works for your domain."

## 5. 쪽의 종류 (Architecture)

원문이 드는 것은 이렇다: "Summaries, entity pages, concept pages, comparisons, an overview, a synthesis."

- 이름과 종류를 늘어놓았을 뿐 쪽마다의 양식, 길이, 폴더, 이름 짓는 법은 정하지 않았다.
- 요약(summary)은 자료 하나에 대한 쪽, 개체(entity)는 사람·기관·물건처럼 이름이 있는 것에 대한 쪽, 개념(concept)은 생각이나 주제에 대한 쪽으로 읽힌다. **이 구분은 풀이이며 원문은 정의하지 않는다.**

## 6. 세 가지 일 (Operations)

**넣기 (Ingest).** 새 자료를 원본에 두고 LLM에게 처리하라고 한다. 원문이 드는 흐름의 예: "the LLM reads the source, discusses key takeaways with you, writes a summary page in the wiki, updates the index, updates relevant entity and concept pages across the wiki, and appends an entry to the log."

- 자료 하나가 여러 쪽을 건드린다: "A single source might touch 10-15 wiki pages."
- 하나씩 넣으며 지켜보는 것은 글쓴이의 취향이고 한꺼번에 넣어도 된다: "But you could also batch-ingest many sources at once with less supervision."

**묻기 (Query).** 쪽을 찾아 읽고 출처를 달아 답한다. 답의 꼴은 물음에 따라 다르다. 원문이 중요하다고 한 것은 답도 쌓인다는 점이다: "good answers can be filed back into the wiki as new pages."

**점검 (Lint).** 때때로 위키의 건강을 본다. 원문이 보라고 한 것:

- "contradictions between pages"
- "stale claims that newer sources have superseded"
- "orphan pages with no inbound links"
- "important concepts mentioned but lacking their own page"
- "missing cross-references"
- "data gaps that could be filled with a web search"

## 7. 두 개의 특별한 파일 (Indexing and logging)

| | `index.md` | `log.md` |
|---|---|---|
| 무엇을 따르나 | 내용. "It's a catalog of everything in the wiki" | 때. "It's an append-only record of what happened and when" |
| 담는 것 | 쪽마다 링크와 한 줄 요약. 갈래별로 모음 | 넣기, 묻기, 점검이 있었던 것 |
| 언제 고치나 | "The LLM updates it on every ingest." | 일이 있을 때마다 뒤에 붙인다 |
| 무엇에 쓰나 | 물음이 오면 먼저 읽고 필요한 쪽으로 들어간다 | 최근에 무엇을 했는지 안다 |

- 색인만으로 되는 크기에 대한 글쓴이의 말: "This works surprisingly well at moderate scale (~100 sources, ~hundreds of pages)".
- 기록의 머리를 같은 꼴로 시작하면 간단한 도구로 읽힌다. 원문의 예: `## [2026-04-02] ingest | Article Title`

## 8. 골라 쓰는 것 (Optional: CLI tools, Tips and tricks)

- 커지면 찾는 도구가 필요해진다: "at small scale the index file is enough, but as the wiki grows you want proper search." 예로 든 것은 qmd이고, 간단한 것을 직접 만들어도 된다고 한다.
- Obsidian Web Clipper, 그림을 내려받아 두기, 그래프 보기, Marp, Dataview는 요령으로 든 것이다. 패턴을 이루는 것이 아니다.
- 위키는 마크다운 파일의 git 저장소일 뿐이다: "The wiki is just a git repo of markdown files."

## 9. 원문이 정하지 않은 것 (Note)

"This document is intentionally abstract. It describes the idea, not a specific implementation." 폴더 구조, 스키마의 관례, 쪽의 양식, 도구는 저마다 다르며 "Everything mentioned above is optional and modular — pick what's useful, ignore what isn't."라고 한다.

그래서 **"이것이 정말 그 패턴인가"라는 물음의 대부분은 이 절에서 풀린다.** 폴더 이름, 그 이름의 언어, 쪽의 길이, 쪽 하나에 사실을 얼마나 담는지는 원문이 정하지 않았다. 원문에 없는 규칙을 들어 어떤 위키를 패턴에 어긋난다고 하는 것은 잘못이다.

## 10. 이 패턴이 말하지 않는 것

아래는 원문에 답이 없다. 필요하면 그 위키의 스키마에서 정한다.

- 위키의 글이 틀렸을 때 어떻게 알아내고 되돌리는가(git 저장소라는 것까지만 말한다)
- 모순을 찾은 뒤 어느 쪽을 남기는가
- 위키의 글에 원본의 어디까지를 가리켜 적어야 하는가("with citations"는 묻기의 답에 대한 말이다)
- 개인정보나 남의 자료를 어떻게 다루는가
- 여러 사람이나 여러 에이전트가 함께 쓸 때의 규칙
- 넣기가 중간에 끊겼을 때 어떻게 잇는가
