FROM python:3.13-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STOCKFISH_PATH=/opt/stockfish/stockfish-linux-x86-64-universal \
    STOCKFISH_THREADS=1 \
    STOCKFISH_HASH=32 \
    CHESS_DB=/app/data/local/chess.sqlite3 \
    CHESS_STUDY_HOME=/app/data/local/lyceum \
    PORT=10000

# Use the same Stockfish release as the local project, with CPU autodetection.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl \
    && mkdir -p /opt/stockfish \
    && curl --fail --location --retry 3 \
        https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz \
        --output /tmp/stockfish.tar.gz \
    && echo '9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f  /tmp/stockfish.tar.gz' | sha256sum --check \
    && tar -xzf /tmp/stockfish.tar.gz -C /opt/stockfish --strip-components=1 \
    && test -x "$STOCKFISH_PATH" \
    && rm -f /tmp/stockfish.tar.gz \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 chess \
    && mkdir -p /app/data/local \
    && chown chess:chess /app/data/local

COPY src/ src/
COPY data/knowledge/ data/knowledge/
COPY data/raw_games/g_byrne-fischer-1956-game-of-the-century.pgn data/raw_games/

USER chess
EXPOSE 10000
CMD ["sh", "-c", "exec python -m uvicorn src.api:app --host 0.0.0.0 --port ${PORT}"]
