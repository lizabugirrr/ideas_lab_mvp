#!/usr/bin/env bash
# Запуск у контейнері: API на 127.0.0.1:8000 і Next.js на $PORT.
# Якщо один із процесів падає — зупиняємо контейнер, і хостинг його перезапускає.
set -euo pipefail

if [ -z "${LASER_OPERATOR_TOKEN:-}" ]; then
  echo "LASER_OPERATOR_TOKEN не задано — без нього кабінет оператора відкритий для всіх." >&2
  exit 1
fi
mkdir -p /data

/venv/bin/laser-mvp serve --host 127.0.0.1 --port 8000 &
PORT="${PORT:-3000}" HOSTNAME=0.0.0.0 node /app/web/server.js &

wait -n
exit 1
