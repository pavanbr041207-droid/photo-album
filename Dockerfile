FROM python:3.12-slim

# WeasyPrint needs Pango; fonts so text renders on Linux
RUN apt-get update && apt-get install -y --no-install-recommends \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 libglib2.0-0 fontconfig \
        fonts-dejavu-core fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    ALBUM_DATA=/home/user/data \
    ALBUM_WORKERS=1 \
    ALBUM_MAX_FILES=80 \
    ALBUM_MAX_SESSION_MB=500 \
    ALBUM_MAX_FILE_MB=40 \
    ALBUM_MAX_SESSIONS=2 \
    ALBUM_MAX_BUILDS=1 \
    ALBUM_MAX_RENDERS=1 \
    ALBUM_MIN_FREE_MB=300 \
    ALBUM_TTL_HOURS=3
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY --chown=user album ./album

# Render tells the app which port to use through the PORT variable (default 10000)
CMD ["python", "-m", "album", "web", "--host", "0.0.0.0"]
