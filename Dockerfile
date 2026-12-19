FROM python:3.11-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY bot.py cutter.py config.py messages.py ./
COPY assets ./assets

# The bot runs as an ordinary user and keeps each user's language in /app/data.
RUN useradd --create-home bot && mkdir /app/data && chown bot /app/data
USER bot
VOLUME /app/data

CMD ["python", "bot.py"]
