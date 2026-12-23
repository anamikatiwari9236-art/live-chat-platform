FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --create-home app && mkdir -p /run/app-secrets && chown app /run/app-secrets
COPY . .
USER app

FROM base AS test
USER root
RUN pip install --no-cache-dir -r requirements-dev.txt
USER app
CMD ["pytest", "-q", "-n", "4", "--dist", "worksteal", "-p", "no:cacheprovider"]

FROM base AS runtime
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header", \
     "--ws-per-message-deflate", "false", "--ws-max-size", "65536"]
