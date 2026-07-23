#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

failed=false

echo "Checking root-level custom addons..."
while IFS= read -r manifest; do
  addon="${manifest%/__manifest__.py}"
  if [[ -z "$(git ls-files -- "$addon")" ]]; then
    echo "UNTRACKED ADDON: $addon"
    failed=true
  else
    echo "tracked: $addon"
  fi
done < <(find . -mindepth 2 -maxdepth 2 -name __manifest__.py -print | sed 's#^\./##' | sort)

echo
echo "Checking working tree for source changes not present in the current commit..."
git status --short
if [[ -n "$(git status --porcelain)" ]]; then
  failed=true
fi

echo
if [[ -f .env ]]; then
  docker compose config --quiet
  echo "Compose configuration: valid"
else
  echo "Compose configuration: skipped (.env is intentionally absent)"
fi

if [[ "$failed" == true ]]; then
  echo
  echo "Handoff check FAILED: a fresh clone will not yet match this working tree." >&2
  exit 1
fi

echo "Handoff check passed: committed source matches this working tree."
