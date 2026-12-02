---
name: career-fresh-review
description: "이 하네스의 말마디 대조가 따르는 맥락 없는 리뷰(금붕어 리뷰) 규약이다. 전역 스킬 review-changes에 든 공통 규칙 fresh-review-protocol.md의 사본만 담고 있어, 이 하네스만 받은 사람도 말마디 대조를 할 수 있게 한다. interpret-career-record §9와 그 resources/claim-tracer.md가 가리킬 때만 읽는다. 코드 리뷰, 설계서 검토, 변경 리뷰에는 쓰지 않는다(그것은 전역 review-changes·review-design의 일이고, 이 스킬은 그 일부만 담아 이름을 달리했다)."
---

# 말마디 대조의 리뷰 규약 (`career-fresh-review`)

이 하네스의 ② `interpret-career-record`는 에이전트가 쓴 설명(information)의 말마디가 근거에서 나오는지를, 대화를 모르는 새 리뷰어에게 짚게 한다(말마디 대조). 그 리뷰어를 띄우고 다루는 규칙이 `references/fresh-review-protocol.md`다.

## 1. 반드시 지킬 것

1. **이 스킬은 사본의 일부다.** `references/fresh-review-protocol.md`는 전역 스킬 `review-changes`의 같은 이름 파일을 글자 그대로 옮긴 것이다. 그 스킬의 페르소나·기준·스크립트(`resources/`, `scripts/`)는 옮기지 않았다. 그래서 이름을 바꿨고, 전역 `review-changes`를 대신하지 않는다.
2. **말마디 대조에서 쓰는 절**은 §2(띄울 수 없으면 멈춘다), §3(넘기는 것과 넘기지 않는 것), §4(리뷰어 계약, 지시문에 그대로 넣는다), §5(실패한 리뷰어), §6.1(지적 형식), §9(비용), §10(하네스 부록: 띄우는 도구)이다. 페르소나와 기준은 `interpret-career-record/resources/claim-tracer.md` 하나가 맡는다.
3. **나머지 절**(§7 해소, §8 수렴, §3.2a의 `pack_review_brief.py`, §7.3의 `findings_ledger.py`)은 설계서·코드 리뷰를 위한 것이다. 말마디 대조의 회차 상한은 1이고 해소는 claim-tracer §5대로 한다. 그 절에 나오는 스크립트와 파일이 없어도 말마디 대조는 된다.
4. **본문에 나오는 다른 스킬 이름**(`frame-problem`, `orchestrator`, `agy-integration-manager` 등)은 그 규약을 쓴 쪽의 스킬이다. 없으면 없는 것으로 읽고, 이 하네스에서 필요한 것은 위 2번뿐이다.

## 2. 갖출 것

| 갖출 것 | 왜 | 없을 때 |
|---|---|---|
| 서브에이전트를 띄울 도구 | 같은 맥락의 검토는 대조가 아니다(§2) | 대조를 "안 함 (띄울 도구 없음)"으로 적는다 |
| `interpret-career-record` | 언제, 무엇을 넘기는지 정한다 | 이 스킬을 쓰지 않는다 |

## 3. 고칠 때

- 원본은 전역 `review-changes/references/fresh-review-protocol.md`다. 원본이 바뀌어도 이 사본은 저절로 따라가지 않는다. 고칠 일이 생기면 원본에서 다시 옮기고 날짜를 아래에 적는다.
- 옮긴 날: 2026-12-02
- 출처와 라이선스: `NOTICE.md`
