FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CRISP_HOST=0.0.0.0 \
    CRISP_PORT=8000 \
    CRISP_DB_PATH=/data/crisp.db \
    CRISP_MEDIA_DIR=/data/media

WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 crisp \
    && useradd --uid 10001 --gid crisp --create-home crisp \
    && install -d -o crisp -g crisp /data /data/media /home/crisp/.insightface

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && pip check

COPY run.py ./
COPY app/ ./app/

USER crisp
EXPOSE 8000
HEALTHCHECK --interval=5s --timeout=3s --start-period=5m --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['CRISP_PORT'] + '/login', timeout=2).close()"

CMD ["python", "run.py"]
