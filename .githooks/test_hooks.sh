#!/bin/sh
# 지어낸 저장소에서 훅이 막을 것을 막고 통과시킬 것을 통과시키는지 본다.
# 사용: sh .githooks/test_hooks.sh   (시스템 임시 폴더에 만들고 끝나면 지운다)
set -u
hooks=$(cd "$(dirname "$0")" && pwd)
top=$(mktemp -d)
trap 'rm -rf "$top"' EXIT
fail=0
check() {  # check <기대: ok|block> <설명> <명령...>
    want=$1; what=$2; shift 2
    if "$@" >/dev/null 2>&1; then got=ok; else got=block; fi
    if [ "$got" = "$want" ]; then echo "통과  $what"; else echo "실패  $what (기대 $want, 실제 $got)"; fail=1; fi
}

git init -q --bare "$top/remote.git"
git init -q -b main "$top/w"
cd "$top/w" || exit 2
git config user.name t; git config user.email t@users.noreply.github.com
git config core.hooksPath "$hooks"
git remote add origin "$top/remote.git"
mkdir -p career originals docs preferences; : > career/.gitkeep; : > originals/.gitkeep; : > preferences/.gitkeep
echo 껍데기 > README.md

git add README.md career/.gitkeep originals/.gitkeep preferences/.gitkeep
check ok    "main: 껍데기와 .gitkeep 커밋" git commit -qm 시작
echo 기록 > career/a.md; git add -f career/a.md
check block "main: career/ 커밋" git commit -qm 기록
git reset -q
echo 글 > docs/x.md; git add -f docs/x.md
check block "main: docs/ 커밋" git commit -qm 글
git reset -q
echo 선호 > preferences/communication.md; git add -f preferences/communication.md
check block "main: preferences/ 커밋" git commit -qm 선호
git reset -q; rm preferences/communication.md
echo "연락처 010-1234-5678" > n.md; git add n.md   # 지어낸 번호. check-private: skip
check block "main: 전화번호 꼴" git commit -qm 번호
git reset -q; rm n.md
echo "메일 someone@example.com" > n.md; git add n.md   # 지어낸 주소. check-private: skip
check block "main: 이메일 꼴" git commit -qm 메일
git reset -q; rm n.md
echo "Co-Authored-By: X <noreply@example.com>" > n.md; git add n.md
check ok    "main: noreply 주소는 통과" git commit -qm noreply
check ok    "main 올리기" git push -q origin main

git switch -q -c personal/me
git add -f career/a.md docs/x.md
check ok    "personal: 기록 커밋" git commit -qm 기록
check block "personal 올리기" git push -q origin personal/me
check block "personal을 다른 이름으로 올리기" git push -q origin personal/me:refs/heads/mine
git switch -q -c other
check block "기록이 든 이력의 다른 브랜치 올리기" git push -q origin other
git switch -q main
echo 껍데기2 >> README.md; git commit -qam 껍데기2
check block "main에 personal 합치기(합침 커밋)" git merge -q --no-edit personal/me
git merge --abort >/dev/null 2>&1
check ok    "합치기를 막은 뒤 main 올리기" git push -q origin main
git switch -q -c ff personal/me
check block "personal을 앞질러 감은 브랜치 올리기" git push -q origin ff:main

git switch -q -c personal/pref-only main
echo 선호 > preferences/communication.md; git add -f preferences/communication.md
check ok    "personal: preferences/ 단독 커밋" git commit -qm 선호
git switch -q -c pref-leak personal/pref-only
check block "preferences/ 단독 이력의 비-personal 브랜치 올리기" git push -q origin pref-leak
git switch -q main
echo 껍데기3 >> README.md; git commit -qam 껍데기3
check block "main에 preferences/ 전용 personal 합치기" git merge -q --no-edit personal/pref-only
git merge --abort >/dev/null 2>&1

echo '{}' > .job-manager.risk.json; git add -f .job-manager.risk.json
check block "main: .job-manager.risk.json 커밋" git commit -qm risk
git reset -q HEAD
git switch -q -c personal/risk-test main
git add -f .job-manager.risk.json
check block "personal: .job-manager.risk.json 커밋" git commit -qm risk
git reset -q HEAD
git switch -q -c risk-leak main
git add -f .job-manager.risk.json
git commit -q --no-verify -m "test: risk leak"
check block "비-personal 브랜치에 .job-manager.risk.json 이력 올리기" git push -q origin risk-leak
git switch -q main

[ $fail -eq 0 ] && echo "모두 통과" || echo "실패한 것이 있음"
exit $fail
