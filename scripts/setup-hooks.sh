#!/bin/sh
# 클론 후 한 번 실행: 훅 경로와 커밋 템플릿 연결
set -e
cd "$(dirname "$0")/.."
git config core.hooksPath .githooks
git config commit.template .gitmessage
chmod +x .githooks/commit-msg
echo "hooksPath=.githooks, commit.template=.gitmessage 설정 완료"
