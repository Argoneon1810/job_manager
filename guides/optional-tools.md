# 문서 포맷 지원과 선택 외부 도구 (`guides/optional-tools.md`)

> [← 대문 (`README.md`)](../README.md) · [처음 설정](getting-started.md) · [개인 기록·브랜치 보안](privacy-and-branches.md) · [구조와 스킬](architecture-and-skills.md) · [로컬 모델·dsh (실험)](local-dsh.md)

이 저장소는 외부 도구 없이 Python 3만으로 주요 문서 포맷을 바로 읽습니다. `.hwp`, `.psd`, 구형 `.doc` 파일이 있을 때만 아래 선택 외부 도구를 설치하거나, 수동 변환(PDF·PNG·`.docx`) 대안을 쓸 수 있습니다.

---

## 1. 추가 설치 없이 바로 읽는 기본 포맷 (Python 3 내장)

`tools/extract_source.py`는 외부 PyPI 패키지 없이 사용자 기기에 설치된 Python 3 표준 라이브러리만 사용해 아래 6개 포맷을 OS 임시 경로에 안전하게 해독한 뒤 정리합니다. 이 저장소는 Python 런타임이나 표준 라이브러리를 동봉·재배포하지 않으며, 실행 시 Python 3(PSF License Version 2 및 표준 라이브러리 내부 제3자 라이선스)이 적용됩니다([`THIRD_PARTY_NOTICES.md` §5](../THIRD_PARTY_NOTICES.md) 참고).

- **`tools/extract_source.py` 내장 해독 포맷 (6종)**:
  - 오피스 문서: `.hwpx`, `.docx`, `.pptx`
  - 압축·내보내기 번들: `.zip` (2단 중첩 `.zip` 및 Notion `Markdown & CSV` 내보내기 포함)
  - 웹 아카이브: `.mht`, `.mhtml`
- **에이전트 기본 파일 읽기 도구로 직접 읽는 포맷**: `.md`, `.txt`, `.csv`, `.url`, `.pdf` (Claude Code·Google Antigravity에서는 에이전트가 직접 읽음. `.pdf` 내장 읽기가 없는 DeepSeek Harness 등 텍스트 중심 로컬 모델 환경에서는 아래 선택 도구 `pdfcraft-cli`로 `tools/extract_source.py` 해독 가능)

---

## 2. 내 기기의 포맷 준비 상태 확인

저장소 폴더에서 아래 명령을 실행하면 기본 파서와 선택 외부 도구의 탐지 상태를 한눈에 볼 수 있습니다.

```sh
python -X utf8 tools/extract_source.py doctor
```

---

## 3. 선택 외부 도구 7종 (미동봉 · 무승인 자동 설치 금지)

이 저장소는 아래 외부 도구의 소스 코드·바이너리·패키지를 **동봉·재배포·자동 설치하지 않습니다**. 사용자가 자기 기기에 직접 설치한 경우에만 `tools/extract_source.py`가 선택 호출하며, 미설치 환경에서는 오류로 멈추지 않고 `못 읽은 것` 기록과 수동 변환 대안을 안내합니다.

| 도구 | 지원 포맷 | 환경 변수 재정의 | 미설치 시 동작 및 수동 대안 |
|---|---|---|---|
| `rhwp`, `auto-hwp`, 또는 `rhwp-python` | `.hwp`, `.hwpx`(레이아웃 PDF) | `JOB_MANAGER_RHWP`, `JOB_MANAGER_AUTO_HWP` (`rhwp-python`은 Python 모듈 자동 탐지) | `.hwpx`는 Python 내장 파서로 자동 폴백. `.hwp`는 `못 읽은 것` 기록 후 설치 또는 PDF 수동 변환 안내 (`rhwp` PDF 출력은 `--features native-skia` 빌드 필요; Rust 미설치 환경에서는 비공식 커뮤니티 PyO3 바인딩 `pip install rhwp-python` 선택 가능) |
| `photocraft-cli` | `.psd` (레이어 JSON + PNG 미리보기) | `JOB_MANAGER_PHOTOCRAFT_CLI` | `못 읽은 것` 기록 후 PNG 수동 내보내기 안내 |
| `wordcraft-cli` 또는 `soffice` (LibreOffice) | 구형 `.doc` (`wordcraft-cli` 1순위 텍스트·PDF, `soffice` 폴백 PDF) | `JOB_MANAGER_WORDCRAFT_CLI`, `JOB_MANAGER_SOFFICE` | `못 읽은 것` 기록 후 `.docx`/`.pdf` 수동 저장 안내 |
| `pdfcraft-cli` | `.pdf` (읽기 순서 텍스트 · JSON 메타 · 페이지 PNG, 텍스트 중심 로컬 모델용) | `JOB_MANAGER_PDFCRAFT_CLI` | Claude Code·Antigravity는 내장 PDF 읽기 그대로 사용. 텍스트 전용 로컬 모델(`dsh` 등)에서는 설치 링크 또는 텍스트(`.txt`/`.md`) 수동 변환 안내 |

- **탐지 순서**: `환경 변수 → PATH → OS 표준 설치 위치(Windows %LOCALAPPDATA%\Programs\ArtCraft\*·%PROGRAMFILES%\ArtCraft\*·%PROGRAMFILES%\PhotoCraft/WordCraft/PdfCraft/LibreOffice, macOS 앱 번들, ~/.cargo/bin) / 선택 Python 모듈`
- **설치 동의 원칙**: 에이전트는 사용자 승인 없이 패키지를 설치하지 않습니다. 사용자가 바로 해독을 원할 때만 설치 명령·변경 범위·비공식 패키지 여부·되돌리는 명령(`pip uninstall` 등)·수동 변환 대안을 함께 제시해 명시적 승인을 받습니다.
- **출처와 라이선스**: 7개 외부 도구의 공식 저장소 URL과 라이선스는 [`THIRD_PARTY_NOTICES.md` §4](../THIRD_PARTY_NOTICES.md)에 정리되어 있습니다.

---

## 4. 사용자 정의 외부 도구 연결 (`extractors.json`)

기본 제공 6종 외에 자기 기기에 설치된 다른 변환 CLI(예: `pandoc`, `hwp5txt`, 자체 Python 변환 스크립트)를 연결하거나, 신규 확장자(예: `.rtf`, `.odt`)를 하네스 코드 수정 없이 추가할 수 있습니다.

### 4.1 설정 파일 위치 (저장소 밖 기기 로컬 전용)

탐색 우선순위는 다음과 같습니다. 저장소 내부 경로는 기기 경로 커밋 유출을 막기 위해 읽지 않고 거부합니다.

1. 환경 변수 `JOB_MANAGER_EXTRACTORS_CONFIG`에 지정한 경로
2. 기본 경로 `~/.config/job-manager/extractors.json` (Windows 포함 전 OS 공통)

현재 탐색 경로와 등록 상태는 `python -X utf8 tools/extract_source.py doctor`로 확인할 수 있습니다(파일이 없어도 탐색 기본 경로와 존재 여부를 상시 표시합니다).

### 4.2 `version: 1` 스키마 예시

```json
{
  "version": 1,
  "adapters": [
    {
      "id": "my-hwp",
      "extensions": [".hwp", ".hwpx"],
      "modes": ["auto", "text"],
      "priority": "prepend",
      "command": "hwp5txt",
      "env": "JOB_MANAGER_CUSTOM_MY_HWP",
      "args": ["--output", "{out_dir}/content.txt", "{input}"],
      "stdout_to_text": false,
      "timeout_seconds": 60,
      "outputs": [
        { "kind": "text", "glob": "*.txt" }
      ],
      "install_hint": "pip install pyhwp",
      "manual_alternative": "한컴오피스에서 PDF로 내보내기"
    }
  ]
}
```

- **우선순위 (`priority`)**:
  - `prepend`(기본값): 기존 어댑터 체인보다 1순위로 시도하고, 일반 실패 시 기존 체인으로 자동 폴백합니다.
  - `append`: 기존 어댑터 체인 뒤에 폴백으로 붙입니다.
  - `replace`: 해당 항목의 `modes`에 일치하는 모드에서 기존 체인을 단독 대체합니다.
- **허용 플레이스홀더 4종 (`args`)**: `{input}`(입력 파일 절대 경로), `{out_dir}`(시도별 OS 임시 폴더 절대 경로), `{mode}`(CLI 요청 모드 원형 문자열), `{stem}`(안전 정규화된 파일명 줄기). 이 4종 외 `{...}` 패턴은 스키마 검증에서 제외됩니다.
  - `{mode}`는 사용자 전용 래퍼 스크립트에 요청 모드를 전달하기 위한 선택 토큰입니다. 일반 CLI(`pandoc`, `hwp5txt` 등)는 모드별 플래그가 다를 때 `modes`를 나눈 별도 항목으로 선언하는 편이 안전합니다.
- **텍스트 전용 도구와 `"both"` 모드 주의**: 텍스트만 출력하는 CLI를 `prepend`로 등록할 때 `modes`에 `"both"`를 포함하면 `--mode both` 요청에서 텍스트만 생성하고 성공해 기존 어댑터의 시각 PDF 생성이 생략됩니다. 텍스트 전용 도구는 `modes: ["auto", "text"]`로 한정하세요.
- **내장 직접 읽기 확장자 경계**: 순수 평문(`.txt`, `.md`, `.csv`, `.json`, `.url`)·`.pdf`·이미지(`.png`, `.jpg` 등)는 에이전트가 내장 읽기 도구로 직접 열기 때문에 자동 `inspect` 위임 대상이 아닙니다. 해당 확장자에 사용자 어댑터(예: 이미지 OCR)를 등록한 경우에는 터미널 CLI로 직접 호출하거나 내장 판독이 불가능할 때 선택 활용하세요.

### 4.3 보안 제약과 사용자 신뢰 경계

- **하네스가 강제하는 호출·사후 수집 경계**: `shell=False` 리스트 인자 실행, 시도별 저장소 밖 OS 임시 폴더 격리, 타임아웃(기본 60초, 1~300초 조정) 시 프로세스 트리 강제 종료, `stdout_to_text: true` 64KB 청크 스트리밍(200MB 상한), 출력 수집 시 심볼릭 링크·Windows 디렉터리 정션·경로 탈출 차단 및 200MB/500파일 예산 검사(위반 시 폴백 없이 즉시 중단).
- **Windows `.bat`/`.cmd` 차단**: Windows에서 `.bat`/`.cmd`는 `shell=False`라도 `cmd.exe`를 경유해 명령 주입 위험이 있으므로 탐지 단계에서 차단합니다. 네이티브 `.exe` 또는 `command: "python"`, `args: ["C:/path/to/script.py", "{input}", "{out_dir}"]` 형태를 사용하세요.
- **사용자 신뢰 경계**: 등록한 외부 CLI 바이너리 자체는 OS 샌드박스 없이 사용자 권한으로 실행됩니다. 본인이 직접 신뢰하는 로컬 실행 파일만 등록하세요.

---

## 5. 알려진 포맷·수집 한계

- **Notion 페이지 직접 수집 미포함 (향후 통합 예정)**: Notion 페이지를 읽기 전용으로 직접 수집하는 기능은 별도 수집 도구가 준비된 뒤 통합할 예정입니다. 그전까지는 Notion에서 `Markdown & CSV`로 내보낸 `.zip`(2단 중첩 `.zip` 포함)·`.md`·`.pdf` 파일을 `originals/`에 넣어 `tools/extract_source.py`로 처리할 수 있습니다.
- **이미지 OCR 미내장**: 스캔 이미지나 `.psd` 미리보기 `.png`의 글자 읽기는 에이전트 내장 시각 읽기 도구에 맡기며 별도 OCR 엔진을 동봉하지 않습니다.
- **해독 임시 파일 격리**: `tools/extract_source.py`가 만든 임시 해독 산출물은 저장소 밖 OS 임시 폴더에만 생성되며 읽기·대조 직후 삭제합니다.
