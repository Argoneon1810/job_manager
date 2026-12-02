---
name: career-fresh-review
description: "이 하네스의 말마디 대조가 따르는 맥락 없는 리뷰(금붕어 리뷰) 규약이다. 전역 스킬 review-changes에 든 공통 규칙 fresh-review-protocol.md의 사본만 담고 있어, 이 하네스만 받은 사람도 말마디 대조를 할 수 있게 한다. interpret-career-record §9와 그 resources/claim-tracer.md가 가리킬 때만 읽는다. 코드 리뷰, 설계서 검토, 변경 리뷰에는 쓰지 않는다(그것은 전역 review-changes·review-design의 일이고, 이 스킬은 그 일부만 담아 이름을 달리했다)."
---

# 말마디 대조용 무맥락 리뷰 규약 (`career-fresh-review`)

이 하네스의 ② `interpret-career-record`는 에이전트가 작성한 설명(information)의 각 진술(말마디)이 근거에서 도출되는지를, 대화 맥락이 없는 새 리뷰어에게 검증하게 한다(말마디 대조). 그 리뷰어를 실행하고 결과를 다루는 공통 규칙이 `references/fresh-review-protocol.md`다.

## 1. 반드시 지킬 것

1. **이 스킬은 전역 스킬 중 일부만 발췌한 사본이다.** `references/fresh-review-protocol.md`는 전역 스킬 `review-changes`의 동명 파일을 원문 그대로 옮긴 것이다. `review-changes`의 페르소나·판정 기준·스크립트(`resources/`, `scripts/`)는 포함하지 않았으므로 이름을 달리했으며, 전역 `review-changes`를 대체하지 않는다.
2. **말마디 대조에서 적용하는 절**은 §2(실행 불가 시 중단), §3(전달·제외 범위), §4(리뷰어 계약 — 지시문에 원문 그대로 포함), §5(리뷰어 실패 처리), §6.1(지적 형식), §9(비용), §10(하네스 부록: 실행 도구)뿐이다. 역할 정의와 판정 기준은 `interpret-career-record/resources/claim-tracer.md`가 전담한다.
3. **나머지 절**(§7 해소, §8 수렴, §3.2a의 `pack_review_brief.py`, §7.3의 `findings_ledger.py`)은 설계서·코드 리뷰 전용이다. 말마디 대조의 회차 상한은 1회이며 결과 반영은 `claim-tracer.md`의 호출 세션 안내 5번을 따른다. 해당 절에 언급된 스크립트나 파일이 없어도 말마디 대조는 정상 동작한다.
4. **규약 본문에 언급된 다른 스킬 이름**(`frame-problem`, `orchestrator`, `agy-integration-manager` 등)은 원본 전역 규약을 작성한 측의 스킬이다. 현재 환경에 없으면 없는 것으로 간주하고, 이 하네스에서는 위 2번 항목만 사용한다.

## 2. 사전 조건

| 사전 조건 | 이유 | 없을 때의 조치 |
|---|---|---|
| 서브에이전트 실행 도구 | 같은 대화 맥락의 검토는 독립 대조가 아니다(§2) | `말마디 대조`를 `안 함 (이 하네스에 띄울 도구가 없음)`으로 적는다 |
| `interpret-career-record` | 언제 무엇을 전달해 대조할지 정의한다 | 이 스킬을 단독으로 사용하지 않는다 |

## 3. 사본 갱신 시

- 원본은 전역 `review-changes/references/fresh-review-protocol.md`다. 전역 원본이 바뀌어도 이 사본은 자동 동기화되지 않는다. 갱신이 필요하면 원본에서 다시 복사하고 아래 날짜를 업데이트한다.
- 마지막 동기화 날짜: 2026-12-02
- 출처와 라이선스: `NOTICE.md`
