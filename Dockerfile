FROM python:3.13-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml .
COPY src ./src
COPY config ./config
COPY migrations ./migrations
COPY alembic.ini .
RUN pip install --no-cache-dir '.[postgres]'
EXPOSE 8000
CMD ["uvicorn", "amis.api:app", "--host", "0.0.0.0", "--port", "8000"]
