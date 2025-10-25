# backend/Dockerfile
FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=prod \
    PORT=8000

WORKDIR /app

# these paths are correct because context is ./backend
COPY requirements.txt .
RUN pip install --no-cache-dir -U pip \
 && pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE ${PORT}

CMD if [ "$APP_ENV" = "dev" ]; then \
      uvicorn main:app --host 0.0.0.0 --port ${PORT} --reload; \
    else \
      uvicorn main:app --host 0.0.0.0 --port ${PORT}; \
    fi
