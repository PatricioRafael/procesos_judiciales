FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt && pip check
COPY . .
RUN groupadd --gid 10001 judicial && useradd --uid 10001 --gid judicial --no-create-home judicial \
    && install -d -o judicial -g judicial -m 0750 /app/staticfiles /app/media /app/logs \
    && chmod 755 /app/entrypoint.sh
USER 10001:10001
EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["gunicorn", "gestion_procesos.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
