FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY pyproject.toml .
RUN pip install --no-cache-dir django>=5.0 "psycopg[binary]>=3.1"

COPY . .

EXPOSE 8000
CMD ["./manage.py", "runserver", "0.0.0.0:8000"]
