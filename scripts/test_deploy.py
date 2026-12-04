import json
import tempfile

import deploy

SERVICES = {"backend": {"path": "backend", "secrets": ["ANTHROPIC_API_KEY", "DATABASE_URL"], "env": {"A": "1,2"},
                        "stg_secrets": {"DATABASE_URL": "DATABASE_URL_STG"}},
            "ml-worker": {"path": "ai/worker", "flags": ["--memory=2Gi"]}}


def env_of(run):
    return json.loads(open(run[run.index("--env-vars-file") + 1]).read())


with tempfile.TemporaryDirectory() as d:
    cmds = list(deploy.commands(SERVICES, "p", "123", "europe-central2", "run@p", "abc", d))
    assert [c[1] for c in cmds] == ["build", "push", "build", "push", "run", "run"]  # all builds before any deploy
    build, push, run = cmds[0], cmds[1], cmds[4]
    assert build[-1].endswith("/backend") and push[-1] == "europe-central2-docker.pkg.dev/p/bhl/backend:abc"
    assert run[3] == "backend" and run[run.index("--image") + 1] == push[-1]
    assert run[run.index("--set-secrets") + 1] == "ANTHROPIC_API_KEY=ANTHROPIC_API_KEY:latest,DATABASE_URL=DATABASE_URL:latest"
    assert env_of(run) == {"BACKEND_URL": "https://backend-123.europe-central2.run.app",
                           "ML_WORKER_URL": "https://ml-worker-123.europe-central2.run.app", "A": "1,2"}
    assert "--set-secrets" not in cmds[5] and cmds[5][-1] == "--memory=2Gi"

with tempfile.TemporaryDirectory() as d:
    cmds = list(deploy.commands(SERVICES, "p", "123", "europe-central2", "run@p", "abc", d, stage="stg"))
    push, run = cmds[1], cmds[4]
    assert push[-1] == "europe-central2-docker.pkg.dev/p/bhl/backend-stg:abc"
    assert run[3] == "backend-stg" and cmds[5][3] == "ml-worker-stg"
    assert run[run.index("--set-secrets") + 1] == "ANTHROPIC_API_KEY=ANTHROPIC_API_KEY:latest,DATABASE_URL=DATABASE_URL_STG:latest"
    assert env_of(run) == {"BACKEND_URL": "https://backend-stg-123.europe-central2.run.app",
                           "ML_WORKER_URL": "https://ml-worker-stg-123.europe-central2.run.app", "A": "1,2"}
print("test_deploy: ok")
