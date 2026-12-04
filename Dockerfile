FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=ghcr.io/astral-sh/uv:0.7.13 /uv /usr/local/bin/uv
COPY requirements-ml.txt requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/uv uv pip install --system -r requirements.txt
COPY deliverywatch ./deliverywatch
COPY splits ./splits
COPY scripts/start-prefect.sh ./scripts/start-prefect.sh
CMD ["uvicorn", "deliverywatch.api:app", "--host", "0.0.0.0", "--port", "8000"]
