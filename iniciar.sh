#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  umask 077
  printf 'DB_PASSWORD=%s\nSECRET_KEY=%s\n' "$(openssl rand -hex 16)" "$(openssl rand -hex 32)" > .env
fi
docker compose up --build -d
echo 'Abre http://localhost:8000'
