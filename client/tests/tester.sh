#!/usr/bin/env bash
# Crée une base PostgreSQL jetable, y installe base.sql et lance les tests. Ni compte ni réseau.
#   client/tests/tester.sh
set -euo pipefail
ici="$(cd "$(dirname "$0")" && pwd)"
bin="$(pg_config --bindir 2>/dev/null || true)"
[ -x "$bin/initdb" ] || bin="$(ls -d /usr/lib/postgresql/*/bin | sort -V | tail -1)"
tmp="$(mktemp -d)"
en_postgres() { if [ "$(id -u)" = 0 ]; then runuser -u postgres -- "$@"; else "$@"; fi; }  # PostgreSQL refuse root
if [ "$(id -u)" = 0 ]; then chown postgres "$tmp"; fi
trap 'en_postgres "$bin/pg_ctl" -D "$tmp/d" -m immediate stop >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
en_postgres "$bin/initdb" -D "$tmp/d" -U postgres -E UTF8 --locale=C >/dev/null
en_postgres "$bin/pg_ctl" -D "$tmp/d" -o "-k $tmp -c listen_addresses=''" -l "$tmp/journal" -w start >/dev/null
executer() { en_postgres "$bin/psql" -h "$tmp" -U postgres -q -X -v ON_ERROR_STOP=1 -o /dev/null 2>&1 <"$1"; }
executer "$ici/faux_supabase.sql"
executer "${BASE_SQL:-$ici/../base.sql}"
if ! sortie="$(executer "$ici/tests.sql")"; then
  echo "$sortie" | grep -v "ok :"
  exit 1
fi
echo "$(grep -c "ok :" <<<"$sortie") vérifications réussies."
