# 출처와 크레딧

## 아이디어는 원작자의 것이다

"LLM Wiki" 패턴은 **Andrej Karpathy**가 쓴 글이 서술한 것이다. 이 스킬은 그 패턴을 따르기 위한 하는 법과 해설이며, 패턴과 아이디어를 새로 만든 것이 아니다.

- 원문: Andrej Karpathy, "LLM Wiki" (`llm-wiki.md`), GitHub gist
- 주소: https://gist.github.com/karpathy/442a6bf555914893e9891c11519de94f
- 원문은 이 폴더에 옮기지 않았다. 위 주소에서 읽는다.

## 언제 무엇을 읽었나

| 날 | 일 |
|---|---|
| 2026-11-04 | 이 스킬의 원본(전역 스킬 `wiki-maintainer`)에 원문이 글자 그대로 처음 들어감(그 저장소의 첫 커밋 `9b56208`) |
| 2026-12-01 | 그 사본을 공개된 원문과 대조함. 바이트까지 같았다. 그때 gist의 판은 하나였다 |
| 2026-12-02 | 이 프로젝트에 사본을 만들며 원문만 빼고, 그 원문의 크기와 해시를 다시 셈 |

그때의 원문: 11,985바이트(줄바꿈 LF), sha256 `dc3efe98ae62f23dd08acad13aba2e95287beb20b6bec2f4af0423557fe37401`. 원문을 열어 이 값과 다르면 원문이 그 뒤에 바뀐 것이고, 그때는 원문이 이 스킬보다 앞선다.

```sh
python -X utf8 -c "import hashlib,sys;b=open(sys.argv[1],'rb').read().replace(b'\r\n',b'\n');print(len(b),hashlib.sha256(b).hexdigest())" <내려받은 llm-wiki.md>
```

## 이 폴더의 파일

| 파일 | 무엇 | 누가 썼나 |
|---|---|---|
| `SKILL.md` | 원문의 패턴대로 위키를 세우고 돌보는 법. 원문에 없는 것은 §11에 모아 적음 | 이 스킬을 만든 사람(원문을 읽고 씀) |
| `references/llm-wiki-pattern.md` | 원문의 우리말 해설. 원문의 문장을 따옴표 안에 짧게 따온다 | 같음 |

## 라이선스

원문과 gist에 라이선스 표기가 없다(2026-12-01에 확인). 글 안에서 "designed to be copy pasted to your own LLM Agent"라고 한다. 그래서 이 프로젝트에는 원문을 글자 그대로 옮기지 않고 주소로만 가리키며, 원작자를 위와 같이 밝힌다. 원작자가 라이선스를 밝히거나 빼 달라고 하면 그에 따른다.
