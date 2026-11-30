FROM python:3.12-slim

WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.115.0 uvicorn==0.30.6 "psycopg[binary]==3.3.3" fastembed==0.7.3
COPY app ./app
CMD ["uvicorn", "app.vector_index:app", "--host", "0.0.0.0", "--port", "8090", "--no-access-log"]
