#!/bin/zsh
set -eu
cd "$(dirname "$0")"
if command -v uv >/dev/null 2>&1; then
  nav_uv="$(command -v uv)"
elif [[ -x "$HOME/.local/bin/uv" ]]; then
  nav_uv="$HOME/.local/bin/uv"
else
  print '未找到 uv。请先按 README 的说明安装 uv。'
  exit 1
fi
print 'London Access: http://127.0.0.1:8000'
print '保持此窗口运行；按 Control + C 停止。'
exec "$nav_uv" run --frozen uvicorn london_nav.app:app --host 127.0.0.1 --port 8000
