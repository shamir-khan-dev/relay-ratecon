FROM python:3.13-slim

WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/scripts ./scripts
COPY backend/pytest.ini ./
COPY samples /samples

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app
EXPOSE 8000

CMD ["sh", "-c", "python scripts/seed_demo.py --reset --offline && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
