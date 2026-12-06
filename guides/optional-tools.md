# 문서 포맷 지원과 선택 외부 도구 (`guides/optional-tools.md`)

> [← 대문 (`README.md`)](../README.md) · [처음 설정](getting-started.md) · [개인 기록·브랜치 보안](privacy-and-branches.md) · [구조와 스킬](architecture-and-skills.md)

이 저장소는 외부 도구 없이 Python 3만으로 주요 문서 포맷을 바로 읽습니다. `.hwp`, `.psd`, 구형 `.doc` 파일이 있을 때만 아래 선택 외부 도구를 설치하거나, 수동 변환(PDF·PNG·`.docx`) 대안을 쓸 수 있습니다.

---

## 1. 추가 설치 없이 바로 읽는 기본 포맷 (Python 3 내장)

`tools/extract_source.py`는 외부 PyPI 패키지 없이 사용자 기기에 설치된 Python 3 표준 라이브러리만 사용해 아래 6개 포맷을 OS 임시 경로에 안전하게 해독한 뒤 정리합니다. 이 저장소는 Python 런타임이나 표준 라이브러리를 동봉·재배포하지 않으며, 실행 시 Python 3(PSF License Version 2 및 표준 라이브러리 내부 제3자 라이선스)이 적용됩니다([`THIRD_PARTY_NOTICES.md` §5](../THIRD_PARTY_NOTICES.md) 참고).

- **`tools/extract_source.py` 내장 해독 포맷 (6종)**:
  - 오피스 문서: `.hwpx`, `.docx`, `.pptx`
  - 압축·내보내기 번들: `.zip` (2단 중첩 `.zip` 및 Notion `Markdown & CSV` 내보내기 포함)
  - 웹 아카이브: `.mht`, `.mhtml`
- **에이전트 기본 파일 읽기 도구로 직접 읽는 포맷**: `.md`, `.txt`, `.csv`, `.url`, `.pdf` (`extract_source.py`를 거치지 않고 에이전트가 직접 읽음)

---

## 2. 내 기기의 포맷 준비 상태 확인

저장소 폴더에서 아래 명령을 실행하면 기본 파서와 선택 외부 도구의 탐지 상태를 한눈에 볼 수 있습니다.

```sh
python -X utf8 tools/extract_source.py doctor
```

---

## 3. 선택 외부 도구 6종 (미동봉 · 무승인 자동 설치 금지)

이 저장소는 아래 외부 도구의 소스 코드·바이너리·패키지를 **동봉·재배포·자동 설치하지 않습니다**. 사용자가 자기 기기에 직접 설치한 경우에만 `tools/extract_source.py`가 선택 호출하며, 미설치 환경에서는 오류로 멈추지 않고 `못 읽은 것` 기록과 수동 변환 대안을 안내합니다.

| 도구 | 지원 포맷 | 환경 변수 재정의 | 미설치 시 동작 및 수동 대안 |
|---|---|---|---|
| `rhwp`, `auto-hwp`, 또는 `rhwp-python` | `.hwp`, `.hwpx`(레이아웃 PDF) | `JOB_MANAGER_RHWP`, `JOB_MANAGER_AUTO_HWP` (`rhwp-python`은 Python 모듈 자동 탐지) | `.hwpx`는 Python 내장 파서로 자동 폴백. `.hwp`는 `못 읽은 것` 기록 후 설치 또는 PDF 수동 변환 안내 (`rhwp` PDF 출력은 `--features native-skia` 빌드 필요; Rust 미설치 환경에서는 비공식 커뮤니티 PyO3 바인딩 `pip install rhwp-python` 선택 가능) |
| `photocraft-cli` | `.psd` (레이어 JSON + PNG 미리보기) | `JOB_MANAGER_PHOTOCRAFT_CLI` | `못 읽은 것` 기록 후 PNG 수동 내보내기 안내 |
| `wordcraft-cli` 또는 `soffice` (LibreOffice) | 구형 `.doc` (`wordcraft-cli` 1순위 텍스트·PDF, `soffice` 폴백 PDF) | `JOB_MANAGER_WORDCRAFT_CLI`, `JOB_MANAGER_SOFFICE` | `못 읽은 것` 기록 후 `.docx`/`.pdf` 수동 저장 안내 |

- **탐지 순서**: `환경 변수 → PATH → OS 표준 설치 위치(Windows %PROGRAMFILES% PhotoCraft/WordCraft/LibreOffice, macOS 앱 번들, ~/.cargo/bin) / 선택 Python 모듈`
- **설치 동의 원칙**: 에이전트는 사용자 승인 없이 패키지를 설치하지 않습니다. 사용자가 바로 해독을 원할 때만 설치 명령·변경 범위·비공식 패키지 여부·되돌리는 명령(`pip uninstall` 등)·수동 변환 대안을 함께 제시해 명시적 승인을 받습니다.
- **출처와 라이선스**: 6개 외부 도구의 공식 저장소 URL과 라이선스는 [`THIRD_PARTY_NOTICES.md` §4](../THIRD_PARTY_NOTICES.md)에 정리되어 있습니다.

---

## 4. 알려진 포맷·수집 한계

- **Notion 페이지 직접 수집 미포함 (향후 통합 예정)**: Notion 페이지를 읽기 전용으로 직접 수집하는 기능은 별도 수집 도구가 준비된 뒤 통합할 예정입니다. 그전까지는 Notion에서 `Markdown & CSV`로 내보낸 `.zip`(2단 중첩 `.zip` 포함)·`.md`·`.pdf` 파일을 `originals/`에 넣어 `tools/extract_source.py`로 처리할 수 있습니다.
- **이미지 OCR 미내장**: 스캔 이미지나 `.psd` 미리보기 `.png`의 글자 읽기는 에이전트 내장 시각 읽기 도구에 맡기며 별도 OCR 엔진을 동봉하지 않습니다.
- **해독 임시 파일 격리**: `tools/extract_source.py`가 만든 임시 해독 산출물은 저장소 밖 OS 임시 폴더에만 생성되며 읽기·대조 직후 삭제합니다.
