FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CAIFE_PROJECT_ROOT=/app \
    TOKENIZERS_PARALLELISM=false

RUN apt-get update && apt-get install -y --no-install-recommends nodejs && rm -rf /var/lib/apt/lists/*

WORKDIR /app
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.8.0
RUN pip install --no-cache-dir transformers==4.57.3 peft==0.17.1 fastapi==0.115.0 "psycopg[binary]==3.3.3"
COPY . /app/review_app
CMD ["python", "/app/review_app/qwen_training.py"]
