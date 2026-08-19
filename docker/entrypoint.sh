#!/usr/bin/env sh
# Point d'entrée commun aux conteneurs applicatifs.
set -e

# Attend que PostgreSQL réponde (dépendance réseau, sans outil externe).
python - <<'PY'
import os
import time

import psycopg

url = os.environ.get("DATABASE_URL", "")
if url.startswith("postgres"):
    for tentative in range(30):
        try:
            psycopg.connect(url, connect_timeout=2).close()
            break
        except Exception:
            print(f"Base indisponible, nouvelle tentative ({tentative + 1}/30)...")
            time.sleep(1)
    else:
        raise SystemExit("PostgreSQL injoignable après 30 tentatives.")
PY

exec "$@"
