#!/bin/sh
# 실험 브랜치(exp/<이름>)의 PR은 experiments/<이름>/ 안만 바꿀 수 있다.
# 사용: sh scripts/check-exp-scope.sh <브랜치 이름> <기준 커밋> <대상 커밋>
# exp/ 로 시작하지 않는 브랜치는 검사하지 않는다(공용 문서·도구는 docs/*, chore/* 등으로 올린다).
set -eu
branch="$1"; base="$2"; head="$3"
case "$branch" in
  exp/*) ;;
  *) echo "exp/ 브랜치가 아니라 범위 검사를 건너뜀: $branch"; exit 0 ;;
esac
name="${branch#exp/}"
allowed="experiments/$name/"
bad=""
for f in $(git diff --name-only "$base" "$head"); do
  case "$f" in
    "$allowed"*) ;;
    *) bad="$bad
  $f" ;;
  esac
done
if [ -n "$bad" ]; then
  echo "실험 브랜치 $branch 는 $allowed 안만 바꿀 수 있다. 범위 밖 변경:$bad"
  echo "공용 문서·도구(CLAUDE.md, README.md, docs/, vlm/, tests/ 등)는 총괄이 main 으로 PR 한다."
  exit 1
fi
echo "범위 검사 통과: $branch -> $allowed"
