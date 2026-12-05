# Ollama (local model server)

Runs in Docker, CPU only, on `localhost:11434`. Default model: `qwen3:8b` (override with `OLLAMA_MODEL`).

- Start: `ai/ollama/up.sh`. It creates or starts the container `ollama` (volume `ollama`, `--restart unless-stopped`) and pulls the model. Safe to run again.
- Smoke test: `python3 ai/ollama/smoke.py`. One `/api/chat` call; prints the reply and the seconds. Needs the model, so it is not part of `check.sh`.
- Stop: `docker stop ollama`.
