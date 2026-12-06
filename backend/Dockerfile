FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.py .

ENV XIAOBAN_DB_PATH=/app/data/xiaoban.db
ENV XIAOBAN_AI_PROVIDER=mock
ENV XIAOBAN_ALLOW_LEGACY_TOKEN=true

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
