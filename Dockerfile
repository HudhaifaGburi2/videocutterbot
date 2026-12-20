FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bot.py cutter.py config.py messages.py ./
COPY assets ./assets

# GET /health answers 200 while the bot runs (port set by HEALTH_PORT).
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4)"

# The bot runs as an ordinary user and keeps each user's language in /app/data.
RUN useradd --create-home bot && mkdir /app/data && chown bot /app/data
USER bot
VOLUME /app/data

CMD ["python", "bot.py"]
