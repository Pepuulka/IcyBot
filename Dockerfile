FROM python:3.11-slim

WORKDIR /app

# Install Linux Stockfish engine and Persian-compatible font for $fal cards
RUN apt-get update && apt-get install -y --no-install-recommends \
    stockfish \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY . .

RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir --no-deps ./vasl-lib

CMD ["python", "-u", "bot_main.py"]