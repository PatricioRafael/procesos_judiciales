FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
WORKDIR /app

FROM base AS deps
COPY deploy/requirements.lock requirements.txt ./
RUN python -m venv /opt/venv && pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock && pip check

FROM base AS runtime
COPY --from=deps /opt/venv /opt/venv
COPY catalogos/ catalogos/
COPY common/ common/
COPY core_api/ core_api/
COPY gestion_procesos/ gestion_procesos/
COPY procesos/ procesos/
COPY usuarios/ usuarios/
COPY static/ static/
COPY templates/ templates/
COPY deploy/health.py deploy/
COPY manage.py entrypoint.sh ./
RUN groupadd --gid 10001 judicial && useradd --uid 10001 --gid judicial --no-create-home judicial \
    && install -d -o judicial -g judicial -m 0750 /app/staticfiles /app/media /app/logs \
    && chmod 755 /app/entrypoint.sh
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["gunicorn", "gestion_procesos.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
