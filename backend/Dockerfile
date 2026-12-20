FROM python:3.13-slim

WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/scripts ./scripts
COPY backend/pytest.ini ./
COPY samples /samples
COPY evals/report-offline.json evals/report-auto-run1.json evals/report-live.json /evals/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    DATABASE_URL=sqlite:////tmp/relay-data/relay.db \
    STORAGE_DIR=/tmp/relay-uploads

RUN useradd --create-home --uid 10001 relay && mkdir -p /tmp/relay-data /tmp/relay-uploads && chown -R relay:relay /tmp/relay-data /tmp/relay-uploads
USER relay
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]

CMD ["sh", "-c", "python scripts/seed_demo.py --reset --offline && python scripts/import_eval.py --file /evals/report-offline.json && python scripts/import_eval.py --file /evals/report-auto-run1.json && python scripts/import_eval.py --file /evals/report-live.json && exec uvicorn app.main:app --host 0.0.0.0 --port 8000"]
