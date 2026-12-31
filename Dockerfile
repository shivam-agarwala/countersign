FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Compiled once here, so it is not done again at every start.
RUN python -m compileall -q app
# One tesseract thread is faster than several fighting over a small CPU.
# MALLOC_ARENA_MAX hands memory back sooner, which matters on a 512 MB server.
ENV OMP_THREAD_LIMIT=1 MALLOC_ARENA_MAX=2 COUNTERSIGN_VAR=/tmp/countersign
EXPOSE 8000
# One worker only: the run queue and its ordering live in this process.
CMD ["sh", "-c", "uvicorn app.serve:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
