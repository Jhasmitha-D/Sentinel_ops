FROM python:3.11-slim
# Text recognition for scanned PDFs in English, Hindi and Tamil.
RUN apt-get update \
  && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng tesseract-ocr-hin tesseract-ocr-tam \
  && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY . .
RUN pip install --no-cache-dir . && useradd --create-home app && mkdir -p .local_storage && chown app .local_storage
USER app
EXPOSE 8000
# The worker uses the same image with: python -m app.worker
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
