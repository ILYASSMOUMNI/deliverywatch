FROM python:3.13-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements-ml.txt requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY deliverywatch ./deliverywatch
COPY splits ./splits
COPY scripts/start-prefect.sh ./scripts/start-prefect.sh
CMD ["uvicorn", "deliverywatch.api:app", "--host", "0.0.0.0", "--port", "8000"]
