"""One /api/chat call to the local Ollama. Prints the reply and the seconds. Stdlib only."""
import json
import os
import sys
import time
import urllib.request

HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")


def main() -> int:
    body = json.dumps({
        "model": MODEL,
        "stream": False,
        "think": False,
        "options": {"temperature": 0},
        "messages": [{"role": "user", "content": "Reply with one short sentence: say hello."}],
    }).encode()
    req = urllib.request.Request(f"{HOST}/api/chat", body, {"Content-Type": "application/json"})
    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            data = json.load(resp)
    except OSError as err:
        print(f"cannot reach Ollama at {HOST}: {err}", file=sys.stderr)
        return 1
    seconds = time.monotonic() - start
    print(f"model: {MODEL}")
    print(f"reply: {data['message']['content'].strip()}")
    print(f"seconds: {seconds:.1f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
