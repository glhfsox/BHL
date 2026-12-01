import json
import tempfile

import deploy

SERVICES = {"backend": {"path": "backend", "secrets": ["ANTHROPIC_API_KEY"], "env": {"A": "1,2"}},
            "ml-worker": {"path": "ai/worker", "flags": ["--memory=2Gi"]}}

with tempfile.TemporaryDirectory() as d:
    cmds = list(deploy.commands(SERVICES, "p", "123", "europe-central2", "run@p", "abc", d))
    assert len(cmds) == 6
    build, push, run = cmds[:3]
    assert build[-1].endswith("/backend") and push[-1] == "europe-central2-docker.pkg.dev/p/bhl/backend:abc"
    assert run[run.index("--set-secrets") + 1] == "ANTHROPIC_API_KEY=ANTHROPIC_API_KEY:latest"
    env = json.loads(open(run[run.index("--env-vars-file") + 1]).read())
    assert env == {"BACKEND_URL": "https://backend-123.europe-central2.run.app",
                   "ML_WORKER_URL": "https://ml-worker-123.europe-central2.run.app", "A": "1,2"}
    assert "--set-secrets" not in cmds[5] and cmds[5][-1] == "--memory=2Gi"
print("test_deploy: ok")
