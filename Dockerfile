FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/app/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home money
COPY *.py schema.sql ./
COPY templates/ ./templates/
COPY static/ ./static/
COPY prompts/ ./prompts/
RUN mkdir -p /app/data && chown -R money:money /app/data
USER money
EXPOSE 8096
CMD ["gunicorn", "--bind", "0.0.0.0:8096", "--preload", "--workers", "2", "--threads", "4", "--timeout", "45", "--access-logfile", "-", "app:create_app()"]
