# Smoke-test service for the deploy pipeline: shows that $PORT, secrets and <NAME>_URL reach the container.
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({
            "ok": True,
            "secret_set": bool(os.environ.get("ANTHROPIC_API_KEY")),  # never echo the value
            "urls": {k: v for k, v in os.environ.items() if k.endswith("_URL")},
        }).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


HTTPServer(("", int(os.environ.get("PORT", "8080"))), Handler).serve_forever()
