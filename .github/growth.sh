#!/usr/bin/env bash
# growth.sh load|save: the encrypted growth numbers live in one file on the branch "growth".
# A missing branch is fine (first run); any other failure stops the job, so the history is never overwritten.
set -euo pipefail
url="https://github.com/$GITHUB_REPOSITORY"
if [ "$1" = load ]; then
  code=0
  git ls-remote --exit-code --heads "$url" growth >/dev/null || code=$?
  if [ "$code" = 2 ]; then echo "first run"; exit 0; fi
  [ "$code" = 0 ] || exit "$code"
  git clone -q --depth 1 --branch growth "$url" growth
  exit 0
fi
[ -f growth/growth.enc ] || exit 0
cd growth
[ -d .git ] || { git init -q -b growth; git remote add origin "$url"; }
git config user.name "paperbot"
git config user.email "paperbot@users.noreply.github.com"
git config http.https://github.com/.extraheader "AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)"
git add growth.enc
git commit -q -m "numbers"
git push -q origin HEAD:growth
