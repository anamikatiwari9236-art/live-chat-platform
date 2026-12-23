FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --timeout 60 --retries 10 -r requirements.txt
RUN useradd --create-home app && mkdir -p /run/app-secrets && chown app /run/app-secrets
COPY . .
USER app

FROM base AS test
USER root
RUN pip install --no-cache-dir --timeout 60 --retries 10 -r requirements-dev.txt
USER app
CMD ["pytest", "-q", "-n", "4", "--dist", "worksteal", "-p", "no:cacheprovider"]

FROM base AS runtime
# Idle connections stay open longer than in Nginx (60 s), so Nginx never reuses one that is closing.
# The default limit is 5 seconds: a worker that is only busy would be killed with all its chats.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header", \
     "--timeout-worker-healthcheck", "30", \
     "--ws-per-message-deflate", "false", "--ws-max-size", "65536", \
     "--timeout-keep-alive", "75"]
