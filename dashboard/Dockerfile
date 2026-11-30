FROM python:3.11-slim

RUN groupadd -r appuser && useradd -r -g appuser appuser

WORKDIR /app

COPY backend/requirements.txt ./dashboard/backend/requirements.txt
RUN pip install --no-cache-dir -r ./dashboard/backend/requirements.txt

COPY backend ./dashboard/backend
COPY frontend ./dashboard/frontend

RUN mkdir -p /app/data && chown -R appuser:appuser /app

USER appuser

ENV PYTHONPATH=/app
ENV SQLITE_PATH=/app/data/dashboard.db

EXPOSE 8080

CMD ["uvicorn", "dashboard.backend.app:app", "--host", "0.0.0.0", "--port", "8080"]
