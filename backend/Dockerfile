FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir --default-timeout=120 --retries 5 -r requirements.txt

COPY qnx_lens ./qnx_lens
COPY pyproject.toml ./

EXPOSE 8000

CMD ["uvicorn", "qnx_lens.api:app", "--host", "0.0.0.0", "--port", "8000"]
