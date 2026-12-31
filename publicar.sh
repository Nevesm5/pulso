#!/usr/bin/env bash
# Cria o repositório no seu GitHub e envia o projeto (rode uma vez)
set -euo pipefail
cd "$(dirname "$0")"
command -v gh >/dev/null || sudo pacman -S --needed github-cli git
gh auth status >/dev/null 2>&1 || gh auth login -s workflow
gh auth setup-git
[ -d .git ] || git init -b main
git add -A
git update-index --chmod=+x build.sh publicar.sh
git commit -m "Primeira versão do Pulso"
gh repo create pulso --private --source . --remote origin --push
