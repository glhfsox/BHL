#!/usr/bin/env python3
"""Build every service in contracts/services.json and deploy it to Cloud Run.

Run by .github/workflows/deploy.yml. Env: GCP_PROJECT, GCP_PROJECT_NUMBER, GCP_REGION, RUN_SA, TAG.
STAGE=stg deploys the staging copy: every service as <name>-stg, with <NAME>_URL pointing at the -stg services.
DRY_RUN=1 prints the commands instead of running them.
"""
import json
import os
import shlex
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "bhl"  # Artifact Registry repo created by scripts/setup-gcp.sh


def url_env(names, project_number, region, suffix=""):
    """<NAME>_URL for every service, so services find each other (deterministic Cloud Run URLs)."""
    return {f"{n.upper().replace('-', '_')}_URL": f"https://{n}{suffix}-{project_number}.{region}.run.app"
            for n in names}


def commands(services, project, project_number, region, run_sa, tag, env_dir, stage=""):
    suffix = f"-{stage}" if stage else ""
    urls = url_env(services, project_number, region, suffix)
    images = {name: f"{region}-docker.pkg.dev/{project}/{REPO}/{name}{suffix}:{tag}" for name in services}
    # build and push everything before deploying anything: a broken build then changes nothing that is running
    for name, svc in services.items():
        yield ["docker", "build", "--platform", "linux/amd64", "-t", images[name], str(ROOT / svc["path"])]
        yield ["docker", "push", images[name]]
    for name, svc in services.items():  # in services.json order: list callees before their callers
        env_file = Path(env_dir) / f"{name}.json"
        env_file.write_text(json.dumps({**urls, **svc.get("env", {})}))
        deploy = ["gcloud", "run", "deploy", name + suffix, "--image", images[name], "--project", project,
                  "--region", region, "--service-account", run_sa, "--allow-unauthenticated",
                  "--env-vars-file", str(env_file), "--quiet"]
        if svc.get("secrets"):
            # staging reads secrets that hold state (DB, bucket) from its own copy, set in stg_secrets
            source = svc.get("stg_secrets", {}) if stage else {}
            deploy += ["--set-secrets", ",".join(f"{s}={source.get(s, s)}:latest" for s in svc["secrets"])]
        yield deploy + svc.get("flags", [])


def main():
    services = json.loads((ROOT / "contracts/services.json").read_text())["services"]
    if not services:
        print("contracts/services.json has no services, nothing to deploy")
        return
    e = os.environ
    with tempfile.TemporaryDirectory() as env_dir:
        for cmd in commands(services, e["GCP_PROJECT"], e["GCP_PROJECT_NUMBER"], e["GCP_REGION"], e["RUN_SA"],
                            e["TAG"], env_dir, e.get("STAGE", "")):
            print("+", shlex.join(cmd), flush=True)
            if not e.get("DRY_RUN"):
                subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
