#!/bin/zsh
set -eu
cd -- "${0:A:h}"
if ! command -v python3 >/dev/null; then
  echo "需要 Python 3.9 或更新版本。"
  exit 1
fi
echo "仅升级未定制的官方 v1.0.0、v1.0.1 或 v1.0.2。将原安装目录改名备份，保留设置。"
read -r "reply?输入 UPGRADE 继续 > "
[[ "$reply" == UPGRADE ]] || exit 0
exec python3 -I -B -S -X utf8 "$PWD/setup.py" upgrade
