#!/usr/bin/env bash
# Start (or create) the Ollama container and pull the model. Safe to run again.
set -euo pipefail

NAME=ollama
MODEL="${OLLAMA_MODEL:-qwen3:8b}"
PORT=11434

if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  docker start "$NAME" >/dev/null
else
  docker run -d --name "$NAME" -v ollama:/root/.ollama -p "$PORT:11434" \
    --restart unless-stopped ollama/ollama >/dev/null
fi

echo "waiting for Ollama on localhost:$PORT ..."
for _ in $(seq 1 60); do
  curl -fs "http://localhost:$PORT/api/version" >/dev/null && break
  sleep 1
done
curl -fs "http://localhost:$PORT/api/version" >/dev/null || { echo "Ollama did not start" >&2; exit 1; }

docker exec "$NAME" ollama pull "$MODEL"
echo "ready: $MODEL on http://localhost:$PORT"
