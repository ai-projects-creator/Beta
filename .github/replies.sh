#!/usr/bin/env bash
# replies.sh load|save: the encrypted memory of the comment replies is one file on the branch "replies".
# A missing branch is fine (first run); any other failure stops the job, so the memory is never overwritten.
set -euo pipefail
url="https://github.com/$GITHUB_REPOSITORY"
fetch() {   # fetch <branch> <file> <folder>: one file, without downloading the videos next to it
  local code=0
  git ls-remote --exit-code --heads "$url" "$1" >/dev/null || code=$?
  if [ "$code" = 2 ]; then echo "no $1 yet"; return 0; fi
  [ "$code" = 0 ] || exit "$code"
  local tmp; tmp=$(mktemp -d)
  git clone -q --depth 1 --no-checkout --filter=blob:none --branch "$1" "$url" "$tmp"
  mkdir -p "$3"
  git -C "$tmp" show "HEAD:$2" > "$3/$2"
}
if [ "$1" = load ]; then
  fetch replies replies.enc replies
  fetch gh-pages state.json site
  cp -r replies replies.before 2>/dev/null || true
  exit 0
fi
[ -f replies/replies.enc ] || exit 0
if cmp -s replies/replies.enc replies.before/replies.enc; then echo "no change"; exit 0; fi
cd replies
git init -q -b replies
git config user.name "paperbot"
git config user.email "paperbot@users.noreply.github.com"
git config http.https://github.com/.extraheader "AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)"
git add replies.enc
git commit -q -m "memory"
git push -q -f "$url" HEAD:replies
