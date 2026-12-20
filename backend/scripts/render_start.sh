#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

# Reset the synthetic demo workspace on each boot. Uploaded PDF bytes and all
# records live in Postgres, so the web service itself can stay stateless.
python scripts/seed_demo.py --reset --offline
python scripts/import_eval.py --file ../evals/report-offline.json
python scripts/import_eval.py --file ../evals/report-auto-run1.json
python scripts/import_eval.py --file ../evals/report-live.json

exec python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
