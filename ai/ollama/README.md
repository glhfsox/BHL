# Ollama (local model server)

Runs in Docker, CPU only, on `localhost:11434`. Default model: `qwen3:8b` (override with `OLLAMA_MODEL`).

- Start: `ai/ollama/up.sh`. It creates or starts the container `ollama` (volume `ollama`, `--restart unless-stopped`) and pulls the model. Safe to run again.
- Smoke test: `python3 ai/ollama/smoke.py`. One `/api/chat` call; prints the reply and the seconds. Needs the model, so it is not part of `check.sh`.
- Stop: `docker stop ollama`.
- Native install instead (uses the GPU; what the measured times in [eval/results.md](../eval/results.md) come from): `ollama pull qwen3:8b`, then `OLLAMA_NUM_PARALLEL=4 ollama serve`, so that `/next` does not wait for intake (four windows of 6144 tokens take 8.6 GB). The container started by `up.sh` does not set `OLLAMA_NUM_PARALLEL`.
