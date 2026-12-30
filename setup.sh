#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
if [ ! -e .env ]; then
  password=$(openssl rand -hex 16)
  (set -C; printf 'ADMIN_PASSWORD=%s\n' "$password" > .env)
  printf 'Пароль администратора (сохранён в .env)  %s\n' "$password"
fi
set -- -f compose.yaml
if grep -q '^CRM_NETWORK=.' .env; then set -- "$@" -f compose.crm.yaml; fi
if grep -q "^DOCS_NETWORK=." .env; then set -- "$@" -f compose.docs.yaml; fi
if grep -q "^DESK_NETWORK=." .env; then set -- "$@" -f compose.desk.yaml; fi
docker compose "$@" up -d --build
echo "Bazaltix Portal · личный кабинет"
docker compose "$@" port portal 8120
