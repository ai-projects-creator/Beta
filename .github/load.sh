#!/usr/bin/env bash
# Fetches the gh-pages branch into site/. A missing branch is fine (first run); any other failure stops the job,
# because starting from an empty state could post something twice.
set -euo pipefail
url="https://github.com/$GITHUB_REPOSITORY"
code=0
git ls-remote --exit-code --heads "$url" gh-pages >/dev/null || code=$?
if [ "$code" = 2 ]; then echo "first run"; exit 0; fi
[ "$code" = 0 ] || exit "$code"
git clone -q --depth 1 --branch gh-pages "$url" site
