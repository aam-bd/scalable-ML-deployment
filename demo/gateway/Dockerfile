FROM python:3.11-slim

# Create non-root user for security
RUN groupadd -r appuser && useradd -r -g appuser appuser

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY main.py .

# Switch to non-root user
USER appuser

EXPOSE 8000

ENV TF_SERVING_URL=http://10.13.130.137:30501/v1/models/classifier:predict

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
