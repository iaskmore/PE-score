#!/bin/bash
set -eu
cd "$(dirname "$0")"
pids="$(/usr/sbin/lsof -nP -iTCP:8767 -sTCP:LISTEN -t || true)"
for pid in $pids; do
    folder="$(/usr/sbin/lsof -a -p "$pid" -d cwd -Fn | /usr/bin/sed -n 's/^n//p')"
    if [ "$folder" = "$(pwd -P)" ] && /bin/ps -p "$pid" -o command= | /usr/bin/grep -Eq 'run\.py .*--wifi( |$)'; then
        /bin/kill -TERM "$pid"
        echo '已请求停止同网试用。不会删除已保存的成绩和签名。'
        exit 0
    fi
done
echo '此目录未找到运行中的同网试用服务。'
