#!/usr/bin/env bash
# One-time GCP setup for deploys to Cloud Run. Idempotent: safe to re-run.
# Needs: gcloud (logged in, project with billing), gh (logged in, admin on the repo).
# Usage: scripts/setup-gcp.sh PROJECT_ID [REGION]
set -euo pipefail
PROJECT=${1:?usage: scripts/setup-gcp.sh PROJECT_ID [REGION]}
REGION=${2:-europe-central2}
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)
NUM=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
RUN_SA=bhl-run@$PROJECT.iam.gserviceaccount.com
DEPLOY_SA=bhl-deploy@$PROJECT.iam.gserviceaccount.com
g() { gcloud --project "$PROJECT" --quiet "$@"; }
bind() { g projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$1" --role "$2" --condition=None >/dev/null; }

g services enable iam.googleapis.com run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com

g artifacts repositories describe bhl --location "$REGION" >/dev/null 2>&1 ||
  g artifacts repositories create bhl --repository-format docker --location "$REGION"

# runtime identity of every service: reads secrets. shortcut: all services may read all secrets; split per service if needed
g iam service-accounts describe "$RUN_SA" >/dev/null 2>&1 || g iam service-accounts create bhl-run
bind "$RUN_SA" roles/secretmanager.secretAccessor

# identity of the GitHub deploy workflow
g iam service-accounts describe "$DEPLOY_SA" >/dev/null 2>&1 || g iam service-accounts create bhl-deploy
bind "$DEPLOY_SA" roles/run.admin
bind "$DEPLOY_SA" roles/artifactregistry.writer
g iam service-accounts add-iam-policy-binding "$RUN_SA" --member "serviceAccount:$DEPLOY_SA" \
  --role roles/iam.serviceAccountUser >/dev/null

# Workload Identity Federation: only workflows of this repo running on main (prod) or dev (staging) can act as the
# deploy account; no JSON keys
COND="assertion.repository=='$REPO' && assertion.ref in ['refs/heads/main', 'refs/heads/dev']"
g iam workload-identity-pools describe github --location global >/dev/null 2>&1 ||
  g iam workload-identity-pools create github --location global
if g iam workload-identity-pools providers describe github --location global --workload-identity-pool github \
  >/dev/null 2>&1; then
  g iam workload-identity-pools providers update-oidc github --location global --workload-identity-pool github \
    --attribute-condition "$COND"
else
  g iam workload-identity-pools providers create-oidc github --location global --workload-identity-pool github \
    --issuer-uri https://token.actions.githubusercontent.com \
    --attribute-mapping google.subject=assertion.sub,attribute.repository=assertion.repository \
    --attribute-condition "$COND"
fi
POOL=projects/$NUM/locations/global/workloadIdentityPools/github
g iam service-accounts add-iam-policy-binding "$DEPLOY_SA" --role roles/iam.workloadIdentityUser \
  --member "principalSet://iam.googleapis.com/$POOL/attribute.repository/$REPO" >/dev/null

gh variable set GCP_PROJECT -b "$PROJECT"
gh variable set GCP_PROJECT_NUMBER -b "$NUM"
gh variable set GCP_REGION -b "$REGION"
gh variable set RUN_SA -b "$RUN_SA"
gh variable set DEPLOY_SA -b "$DEPLOY_SA"
gh variable set WIF_PROVIDER -b "$POOL/providers/github"
echo "done: deploys from $REPO go to project $PROJECT ($REGION)"
