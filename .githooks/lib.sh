# 개인 기록을 공개되는 브랜치에 들이지 않고 올리지 않게 하는 훅들이 함께 쓴다.
# 켜기: git config core.hooksPath .githooks

# 개인 기록의 자리. 이 경로의 파일은 personal/ 브랜치에만 커밋하고 어디로도 올리지 않는다.
PERSONAL_PATHS='^(career|originals|for-agent|legacy|docs|preferences|\.agents/overrides)/'

# 빈 폴더를 남기는 파일은 공개해도 된다.
personal_only() {
    grep -E "$PERSONAL_PATHS" | grep -vE '(^|/)\.gitkeep$'
}

# 브랜치 불문(main, personal/* 모두) 커밋·푸시 금지 경로(루트 및 하위 경로 모두).
NEVER_COMMIT_PATHS='(^|/)\.job-manager\.risk\.json$'

never_commit_only() {
    grep -E "$NEVER_COMMIT_PATHS"
}

forbidden_push_paths() {
    grep -E "$PERSONAL_PATHS|$NEVER_COMMIT_PATHS" | grep -vE '(^|/)\.gitkeep$'
}

# 전화번호, 주민등록번호, 이메일의 꼴. noreply 주소(…@users.noreply.github.com 따위)와 "check-private: skip"이 붙은 줄은 뺀다.
PRIVATE='(^|[^0-9])01[0-9][- ]?[0-9]{3,4}[- ]?[0-9]{4}([^0-9]|$)|(^|[^0-9])[0-9]{6}-[1-4][0-9]{6}([^0-9]|$)|[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}'

private_lines() {
    grep -E "$PRIVATE" | grep -v 'noreply' | grep -v 'check-private: skip'
}

is_personal_branch() {
    case "$1" in
        personal/*|refs/heads/personal/*) return 0 ;;
        *) return 1 ;;
    esac
}
