FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu fonts-wqy-microhei \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 botdiff

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/data && chown botdiff:botdiff /app/data

ENV PYTHONUNBUFFERED=1
# Moins de réserves de mémoire gardées par chaque fil : les cartes se dessinent dans plusieurs fils.
ENV MALLOC_ARENA_MAX=2
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["python", "main.py"]
