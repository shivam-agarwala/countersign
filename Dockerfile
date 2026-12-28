FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# One tesseract thread is faster than several fighting over a small CPU.
ENV OMP_THREAD_LIMIT=1 COUNTERSIGN_VAR=/tmp/countersign
# One worker only: the run queue and its ordering live in this process.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
