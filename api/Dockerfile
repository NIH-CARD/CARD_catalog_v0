# Build from the repo root, so the image can include the data:
#   docker build -f api/Dockerfile -t card-catalog-api .
FROM python:3.11-slim

WORKDIR /srv/api

COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api/*.py api/schema.sql ./
COPY tables /tmp/tables
RUN python build_db.py --tables-dir /tmp/tables && rm -rf /tmp/tables

USER nobody
EXPOSE 8000
# Cloud Run sets PORT
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8000}"]
