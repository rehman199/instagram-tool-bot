FROM python:3.13-slim

# ffmpeg extracts audio and samples frames; tesseract does the on-screen OCR.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py .

# Whisper weights download on first transcription; keep them on a volume so a
# rebuild does not re-download them.
ENV HF_HOME=/models
ENV XDG_CACHE_HOME=/models

EXPOSE 8899

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8899"]
