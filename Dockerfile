FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home storage && mkdir data && chown storage data
COPY app app
COPY scripts scripts
COPY alembic alembic
COPY alembic.ini .
USER storage
CMD ["sh","-c","python -m scripts.init_db && exec python -m uvicorn app.main:app --host 0.0.0.0 --port 8000"]
