FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=3000 \
    DEBUG=0 \
    DB_PATH=/data/boardingys.sqlite3 \
    SECRET_KEY_FILE=/data/.django-secret-key

WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=pip_ca \
    if [ -f /run/secrets/pip_ca ]; then \
        export PIP_CERT=/run/secrets/pip_ca; \
    fi \
    && pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 boardlog \
    && useradd --uid 10001 --gid boardlog --no-create-home --no-log-init --shell /usr/sbin/nologin boardlog \
    && install -d -o boardlog -g boardlog -m 0750 /data

COPY . .
RUN SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')" \
    python manage.py collectstatic --noinput \
    && chmod -R a+rX /app

USER 10001:10001
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import http.client, os; conn = http.client.HTTPConnection('127.0.0.1', int(os.environ['PORT']), timeout=2); conn.request('GET', '/healthz/'); raise SystemExit(0 if conn.getresponse().status == 200 else 1)"]
ENTRYPOINT ["python", "docker-entrypoint.py"]
CMD ["gunicorn", "config.wsgi:application", "--workers", "1", "--threads", "2", "--no-control-socket"]
