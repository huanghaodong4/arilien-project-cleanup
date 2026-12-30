#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if ! command -v python3 >/dev/null; then
  echo "需要 Python 3.9 或更新版本。"
  exit 1
fi
exec python3 -I -B -S -X utf8 "$PWD/arilien-project-cleanup/scripts/vault.py" ask
