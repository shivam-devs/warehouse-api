FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 SQLITE_PATH=/data/warehouse.sqlite3
WORKDIR /app
RUN mkdir /data && chown 10001:10001 /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py .
COPY warehouse warehouse
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn warehouse.wsgi:application --bind 0.0.0.0:${PORT:-8000}"]
