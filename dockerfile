FROM python:3.13-slim

# Don't write .pyc files, and don't buffer logs so `docker logs` is live
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install dependencies first so this layer is cached until requirements change
COPY requirements-api.txt .
RUN pip install --no-cache-dir -r requirements-api.txt

# Only what the API actually imports: app.py plus the review and report modules
COPY app.py .
COPY src/__init__.py src/__init__.py
COPY src/review.py src/review.py
COPY src/reports.py src/reports.py

# Run as a non-root user, and create the folders the app reads and writes
RUN useradd --create-home appuser \
    && mkdir -p /app/logs /app/data \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# python:slim has no curl, so use Python itself for the health check
HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')" || exit 1

# 0.0.0.0 is correct INSIDE the container; docker-compose restricts what the host exposes
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]