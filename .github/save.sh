#!/usr/bin/env bash
# Stores site/ (state.json + pending videos) as a single commit on gh-pages, only when something changed.
set -euo pipefail
[ -d site ] || exit 0
cd site
[ -d .git ] || { git init -q; git remote add origin "https://github.com/$GITHUB_REPOSITORY"; }
git config user.name "paperbot"
git config user.email "paperbot@users.noreply.github.com"
git config http.https://github.com/.extraheader "AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GH_TOKEN" | base64 -w0)"
git add -A
if git rev-parse -q --verify HEAD >/dev/null && git diff --cached --quiet; then echo "no change"; exit 0; fi
git checkout -q --orphan fresh-"$RANDOM"
git commit -q -m "state"
git push -q -f origin HEAD:gh-pages
