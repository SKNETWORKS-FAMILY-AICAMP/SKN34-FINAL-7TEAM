FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY alembic.ini ./
COPY migrations ./migrations

EXPOSE 8000
ENTRYPOINT ["sh", "-c", "python -m alembic upgrade head && python -m app.import_legacy && exec \"$@\"", "caife-backend"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
