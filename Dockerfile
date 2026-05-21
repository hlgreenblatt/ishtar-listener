FROM python:3.11-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

# ffmpeg/ffprobe for media decode; yt-dlp comes via pip pinned in pyproject
# (apt yt-dlp lags significantly behind upstream).
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install deps first for layer caching.
COPY pyproject.toml /app/pyproject.toml
RUN pip install --upgrade pip \
 && pip install \
      "fastapi==0.115.6" \
      "uvicorn[standard]==0.32.1" \
      "pydantic==2.10.3" \
      "pydantic-settings==2.7.0" \
      "python-multipart==0.0.17" \
      "librosa==0.10.2.post1" \
      "numpy==1.26.4" \
      "scipy==1.14.1" \
      "soundfile==0.12.1" \
      "yt-dlp==2025.1.15"

COPY backend  /app/backend
COPY frontend /app/frontend

RUN mkdir -p /app/data /app/downloads

ENV ISHTAR_DATA_DIR=/app/data \
    ISHTAR_DOWNLOAD_DIR=/app/downloads

EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
