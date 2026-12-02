#!/usr/bin/env bash
# Creates the GitHub repo and pushes this project. Needs the GitHub CLI: https://cli.github.com
#   bash deploy/push-to-github.sh [repo-name] [--private]
set -euo pipefail
cd "$(dirname "$0")/.."

NAME="${1:-atlas}"
VIS="--public"; [ "${2:-}" = "--private" ] && VIS="--private"

command -v gh >/dev/null || { echo "Install the GitHub CLI first: https://cli.github.com"; exit 1; }
gh auth status >/dev/null 2>&1 || gh auth login

# Safety net: never publish secrets
if [ -f .env ] || git ls-files --error-unmatch .env >/dev/null 2>&1; then
  echo ".env exists - make sure it is in .gitignore and not committed"; git check-ignore -q .env || exit 1
fi

[ -d .git ] || { git init -b main && git add . && git commit -m "Atlas: initial commit"; }
gh repo create "$NAME" $VIS --source=. --remote=origin --push
echo "Pushed. CI will run at: $(gh repo view --json url -q .url)/actions"
