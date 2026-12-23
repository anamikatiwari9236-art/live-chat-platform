FROM python:3.12-slim
RUN pip install --no-cache-dir --timeout 60 --retries 10 "locust>=2.32,<3" "websocket-client>=1.8,<2" "psycopg[binary]>=3.2,<4"
WORKDIR /loadtest
ENTRYPOINT []
