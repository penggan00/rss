#!/bin/sh

python="$HOME/rss/rss_venv/bin/python"
script="$HOME/rss/mail.py"

if pgrep -f -- "$script" >/dev/null; then
    echo "检测到 mail.py 正在运行，正在停止..."
    pkill -f -- "$script" || true
    sleep 1
fi

"$python" "$script" && echo "脚本执行成功"