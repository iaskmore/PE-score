#!/bin/bash
# Run from either a Finder launcher or the terminal.
set -eu
cd "$(dirname "$0")"
umask 077
export PYTHONDONTWRITEBYTECODE=1
python_cmd=""
for candidate in "$PWD/.venv/bin/python3" "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3" "/opt/homebrew/bin/python3" "/usr/local/bin/python3" "$(command -v python3 || true)"; do
  if [ -x "$candidate" ] && "$candidate" -c 'import sys; assert sys.version_info >= (3,11)' >/dev/null 2>&1; then
    python_cmd="$candidate"; break
  fi
done
if [ -z "$python_cmd" ]; then
  echo "需要 Python 3.11 或更新版本。请先安装 Python，再双击启动。"
  exit 1
fi
if ! "$python_cmd" -c 'import cryptography, PIL, fastapi, uvicorn, argon2, openpyxl, defusedxml, multipart, xlsxwriter, reportlab' >/dev/null 2>&1; then
  echo "首次启动需要准备运行环境，请保持联网。"
  "$python_cmd" -m venv .venv
  python_cmd="$PWD/.venv/bin/python3"
  "$python_cmd" -m pip install -r requirements.txt
fi
echo "启动后将打开浏览器。如网页已在运行，可关闭本次启动窗口。"
echo "运行期间请保留提供服务的终端窗口，按 Control + C 可停止。"
exec "$python_cmd" run.py --open "$@"
