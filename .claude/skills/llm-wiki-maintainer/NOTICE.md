# 출처와 크레딧

## 아이디어는 원작자의 것이다

"LLM Wiki" 패턴은 **Andrej Karpathy**가 쓴 글에서 제안된 것이다. 이 스킬은 그 패턴을 실천하기 위한 일반 운영 절차와 해설이며, 패턴과 아이디어를 새로 만든 것이 아니다.

- 원문: Andrej Karpathy, "LLM Wiki" (`llm-wiki.md`), GitHub gist
- 주소: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f
- 원문 전문은 이 폴더에 포함하지 않았으며 위 주소에서 읽는다.

## 원문 확인 및 대조 이력

| 날짜 | 내용 |
|---|---|
| 2026-11-04 | 이 스킬의 원본(전역 스킬 `wiki-maintainer`)에 원문 전문이 처음 포함됨(해당 저장소 첫 커밋 `9b56208`) |
| 2026-12-01 | 해당 사본을 공개된 원문과 바이트 단위로 대조해 일치 확인(당시 gist 리비전 1개) |
| 2026-12-02 | 이 프로젝트 사본을 만들며 원문 전문은 제외하고, 기준 원문의 바이트 크기와 SHA-256 해시를 재계산해 기록 |

기준 시점의 원문: 11,985바이트(LF 줄바꿈), SHA-256 `dc3efe98ae62f23dd08acad13aba2e95287beb20b6bec2f4af0423557fe37401`. 원문을 열었을 때 이 값과 다르면 이후 원문이 수정된 것이며, 그 경우 원문이 이 스킬보다 앞선다.

```sh
python -X utf8 -c "import hashlib,sys;b=open(sys.argv[1],'rb').read().replace(b'\r\n',b'\n');print(len(b),hashlib.sha256(b).hexdigest())" <내려받은 llm-wiki.md>
```

## 이 폴더의 구성 파일

| 파일 | 역할 | 작성자 |
|---|---|---|
| `SKILL.md` | 원문 패턴대로 위키를 구축·운영하는 절차 (원문에 없는 보강 규칙은 §11에 정리) | 이 스킬의 제작자(원문을 읽고 작성) |
| `references/llm-wiki-pattern.md` | 원문의 한국어 해설 (원문 문장은 따옴표로 짧게 인용) | 동일 |

## 라이선스

원문과 gist에 별도 라이선스 표기가 없다(2026-12-01 확인). 본문에 "designed to be copy pasted to your own LLM Agent"라고 적혀 있으나, 이 프로젝트에는 원문 전문을 옮기지 않고 링크로만 연결하며 원작자를 명시한다. 원작자가 라이선스 조건을 밝히거나 삭제를 요청하면 즉시 따른다.
