---
name: career-fresh-review
description: "이 하네스의 말마디 대조, 사람 설명 독자 오독 점검, 지원 문안 외부 독자 점검, 대규모 후보 비교 무맥락 레드팀이 따르는 맥락 없는 리뷰(금붕어 리뷰) 규약이다. 프로젝트 자립형 1회차 전용 규약(references/fresh-review-protocol.md)을 담아 이 하네스만 받은 사람도 무맥락 1회차 검증을 수행할 수 있게 한다. interpret-career-record §9(resources/claim-tracer.md · 선택 resources/reader-check.md), tailor-application §10 3번(claim-tracer.md · resources/external-reader.md), weigh-career-options §7.1(resources/market-redteam.md)이 가리킬 때만 읽는다. 코드 리뷰, 설계서 검토, 변경 리뷰에는 쓰지 않는다."
---

# 커리어 검증용 무맥락 리뷰 규약 (`career-fresh-review`)

이 하네스의 ② `interpret-career-record`(말마디 대조 · 선택 배경 없는 독자 오독 점검), ③ `tailor-application`(렌즈 A 말마디 대조 · 렌즈 B 외부 독자 점검), ⑤ `weigh-career-options`(대규모 후보 비교 5축 무맥락 레드팀)는 대화 맥락이 없는 새 리뷰어에게 결과물과 지정된 최소 맥락만 넘겨 검증하게 한다. 그 리뷰어를 실행하고 결과를 다루는 공통 규칙이 `references/fresh-review-protocol.md`다.

## 1. 반드시 지킬 것

1. **이 스킬은 프로젝트 자립형 1회차 전용 규약으로 각색한 사본이다.** `references/fresh-review-protocol.md`는 1회차 무맥락 검증에 필요한 절만 남기고 외부 스크립트·다회차 해소·타 전역 스킬 의존을 걷어내 이 저장소 안에서 단독으로 동작하게 정리했다.
2. **적용하는 절**은 §2(실행 불가 시 중단), §3(전달·제외 범위), §4(리뷰어 계약 — 지시문에 원문 그대로 포함), §5(리뷰어 실패 처리), §6.1(지적 형식), §9(비용), §10(하네스 부록: 실행 도구)뿐이다. 역할 정의와 판정 기준은 호출 목적에 따라 `interpret-career-record/resources/claim-tracer.md`(말마디 대조), `interpret-career-record/resources/reader-check.md`(사람 설명 배경 없는 독자 오독 점검), `tailor-application/resources/external-reader.md`(렌즈 B 외부 독자 점검), `weigh-career-options/resources/market-redteam.md`(대규모 후보 비교 무맥락 레드팀)가 전담한다.
3. **나머지 절**(§7 해소, §8 수렴)은 다회차 설계·코드 리뷰 전용이므로 이 자립 규약에서는 번호 연속성 보존용 1줄 안내만 둔다. 회차 상한은 각 리뷰어당 1회이며, 결과 반영은 `claim-tracer.md`의 호출 세션 안내 5번(말마디 대조), `reader-check.md`의 호출 세션 안내 4번(사람 설명 독자 오독 점검), `external-reader.md`의 호출 세션 안내(렌즈 B 외부 독자 점검 및 재대조), `market-redteam.md`의 호출 세션 안내 5번(대규모 후보 비교 레드팀 반론 반영)을 따른다.
4. **전역 스킬·전역 헌법이 없는 환경에서도 그대로 동작한다.** 외부 환경에 별도 전역 스킬(`orchestrator` 등)이나 전역 헌법이 설치되어 있으면 선택 연계하되, 없어도 프로젝트 헌법 `### 4.1`과 이 스킬의 규약만으로 1회차 무맥락 검증을 끝까지 수행한다.

## 2. 사전 조건

| 사전 조건 | 이유 | 없을 때의 조치 |
|---|---|---|
| 서브에이전트 실행 도구 | 같은 대화 맥락의 검토는 독립 대조·외부 독자·레드팀 검증이 아니다(§2) | 말마디 대조는 `안 함 (이 하네스에 띄울 도구가 없음)`으로 적고, 사람 설명 독자 오독 점검(`reader-check.md`)·렌즈 B 외부 독자 검증(`external-reader.md`)·대규모 후보 비교 레드팀(`market-redteam.md`)은 실행 불가 사유를 고지한 뒤 수동 새 세션용 꾸러미 출력 또는 한계 명시 진행 중 사용자 선택을 받는다 |
| `interpret-career-record`, `tailor-application` 또는 `weigh-career-options` | 언제 무엇을 격리 꾸러미로 전달해 검증할지 정의한다(`claim-tracer.md` · `reader-check.md` · `external-reader.md` · `market-redteam.md`) | 이 스킬을 단독으로 사용하지 않는다 |

## 3. 사본 갱신 시

- 이 사본은 프로젝트 자립형으로 각색해 독자 유지한다. 원본 출처와 각색 이력은 `NOTICE.md`를 참고한다.
- 마지막 갱신 날짜: 2026-12-07
- 출처와 라이선스: `NOTICE.md`
