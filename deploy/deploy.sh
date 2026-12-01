#!/usr/bin/env bash
# Deploys LedgerLens to Cloud Run (+ optional Firebase Hosting) with the security and compliance services:
#   Sensitive Data Protection (DLP) · Document AI (second reader) · Model Armor · Identity Platform · Secret Manager ·
#   a least-privilege runtime service account · a hardened bucket · a daily retention purge (Cloud Scheduler).
# Budget-minded defaults: scale to zero, 1 vCPU, request-based billing.
#
# Prereqs: gcloud auth login; a project with billing enabled; GEMINI key in Secret Manager (see below).
#   export PROJECT_ID=your-project REGION=asia-southeast1
#   ./deploy/deploy.sh
#
# Switches (env):
#   AUTH_MODE=workspace|identity_platform   (default workspace: public demo without login)
#   SECURITY=1                              enable DLP + Document AI + Model Armor (default 1)
#   KMS_KEY=projects/.../cryptoKeys/...     optional CMEK for the document bucket
#   LLM_MODE=auto|cache_only                (see below)
set -euo pipefail
PROJECT_ID="${PROJECT_ID:?set PROJECT_ID}"
REGION="${REGION:-asia-southeast1}"
SERVICE="${SERVICE:-ledgerlens-api}"
BUCKET="${BUCKET:-${PROJECT_ID}-ledgerlens-docs}"
MIN_INSTANCES="${MIN_INSTANCES:-0}"   # set 1 only if you accept ~USD 10+/month for an always-warm instance
# auto = live Gemini for new uploads; demo cases replay the bundled recorded run for free. Spend is persisted in
# Firestore, and once BUDGET_CAP_USD (or the key's own billing limit) is reached the site shows a banner and keeps
# serving cached results. cache_only = replay only (new uploads return 503; only the customer letter calls Gemini).
LLM_MODE="${LLM_MODE:-auto}"
BUDGET_CAP_USD="${BUDGET_CAP_USD:-5}"
AUTH_MODE="${AUTH_MODE:-workspace}"
SECURITY="${SECURITY:-1}"
DOCAI_LOCATION="${DOCAI_LOCATION:-us}"          # Document AI regions: us, eu (pages arrive already redacted)
ARMOR_LOCATION="${ARMOR_LOCATION:-$REGION}"
ARMOR_TEMPLATE="${ARMOR_TEMPLATE:-ledgerlens-default}"
SA_NAME="${SA_NAME:-ledgerlens-run}"
KMS_KEY="${KMS_KEY:-}"

cd "$(dirname "$0")/.."
gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format 'value(projectNumber)')
TOKEN() { gcloud auth print-access-token; }
api() { # api METHOD URL [JSON]
  curl -fsS -X "$1" -H "Authorization: Bearer $(TOKEN)" -H "x-goog-user-project: $PROJECT_ID" -H "Content-Type: application/json" \
    ${3:+--data "$3"} "$2"
}

echo "== APIs"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com firestore.googleapis.com \
  storage.googleapis.com secretmanager.googleapis.com generativelanguage.googleapis.com iamcredentials.googleapis.com \
  cloudscheduler.googleapis.com >/dev/null
if [ "$SECURITY" = "1" ]; then
  gcloud services enable dlp.googleapis.com documentai.googleapis.com modelarmor.googleapis.com >/dev/null
fi
if [ "$AUTH_MODE" = "identity_platform" ]; then
  gcloud services enable identitytoolkit.googleapis.com apikeys.googleapis.com >/dev/null
fi

echo "== Firestore + bucket"
gcloud firestore databases describe --database="(default)" >/dev/null 2>&1 || gcloud firestore databases create --location="$REGION" --type=firestore-native
gcloud storage buckets describe "gs://$BUCKET" >/dev/null 2>&1 || gcloud storage buckets create "gs://$BUCKET" --location="$REGION"
# Uniform access only, never public; derived renders expire (they are recomputed on demand).
gcloud storage buckets update "gs://$BUCKET" --uniform-bucket-level-access --public-access-prevention >/dev/null
cat > /tmp/ledgerlens-lifecycle.json <<'JSON'
{"rule": [
  {"action": {"type": "Delete"}, "condition": {"age": 30, "matchesPrefix": ["renders/", "llm_pages/"]}}
]}
JSON
gcloud storage buckets update "gs://$BUCKET" --lifecycle-file=/tmp/ledgerlens-lifecycle.json >/dev/null
if [ -n "$KMS_KEY" ]; then
  gcloud storage service-agent --authorize-cmek="$KMS_KEY" >/dev/null
  gcloud storage buckets update "gs://$BUCKET" --default-encryption-key="$KMS_KEY" >/dev/null
fi

echo "== Runtime service account (least privilege)"
SA="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || gcloud iam service-accounts create "$SA_NAME" --display-name "LedgerLens Cloud Run"
bind() { # retries: a new service account takes a few seconds to propagate to IAM
  for i in 1 2 3 4 5 6; do "$@" >/dev/null 2>&1 && return 0; sleep 10; done; "$@" >/dev/null
}
for role in roles/datastore.user roles/logging.logWriter roles/monitoring.metricWriter; do
  bind gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$SA" --role "$role" --condition=None
done
if [ "$SECURITY" = "1" ]; then
  for role in roles/dlp.user roles/documentai.apiUser roles/modelarmor.user; do
    bind gcloud projects add-iam-policy-binding "$PROJECT_ID" --member "serviceAccount:$SA" --role "$role" --condition=None
  done
fi
bind gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member "serviceAccount:$SA" --role roles/storage.objectAdmin
# signJwt on itself: mints Identity Platform custom tokens for the one-click demo identities
bind gcloud iam service-accounts add-iam-policy-binding "$SA" --member "serviceAccount:$SA" --role roles/iam.serviceAccountTokenCreator

echo "== Secrets"
# Gemini key as a secret: echo -n "$GOOGLE_API_KEY" | gcloud secrets create gemini-api-key --data-file=-
if ! gcloud secrets describe gemini-api-key >/dev/null 2>&1; then
  echo "Secret gemini-api-key missing. Create it with: echo -n \"\$GOOGLE_API_KEY\" | gcloud secrets create gemini-api-key --data-file=-"; exit 1
fi
for s in ledgerlens-token-secret ledgerlens-admin-token; do
  gcloud secrets describe "$s" >/dev/null 2>&1 || (openssl rand -hex 32 | tr -d '\n' | gcloud secrets create "$s" --data-file=- >/dev/null)
done
for s in gemini-api-key ledgerlens-token-secret ledgerlens-admin-token; do
  bind gcloud secrets add-iam-policy-binding "$s" --member "serviceAccount:$SA" --role roles/secretmanager.secretAccessor --condition=None
done

SEC_ENV=""
if [ "$SECURITY" = "1" ]; then
  echo "== Document AI OCR processor ($DOCAI_LOCATION)"
  DOCAI_HOST=$([ "$DOCAI_LOCATION" = "us" ] && echo "us-documentai.googleapis.com" || echo "${DOCAI_LOCATION}-documentai.googleapis.com")
  DOCAI_PROCESSOR_ID="${DOCAI_PROCESSOR_ID:-$(api GET "https://$DOCAI_HOST/v1/projects/$PROJECT_ID/locations/$DOCAI_LOCATION/processors" \
    | python3 -c "import json,sys; d=json.load(sys.stdin); print(next((p['name'].split('/')[-1] for p in d.get('processors',[]) if p.get('displayName')=='ledgerlens-ocr'),''))")}"
  if [ -z "$DOCAI_PROCESSOR_ID" ]; then
    DOCAI_PROCESSOR_ID=$(api POST "https://$DOCAI_HOST/v1/projects/$PROJECT_ID/locations/$DOCAI_LOCATION/processors" \
      '{"type":"OCR_PROCESSOR","displayName":"ledgerlens-ocr"}' | python3 -c "import json,sys; print(json.load(sys.stdin)['name'].split('/')[-1])")
  fi
  echo "   processor $DOCAI_PROCESSOR_ID"

  echo "== Model Armor template $ARMOR_TEMPLATE ($ARMOR_LOCATION)"
  ARMOR="https://modelarmor.${ARMOR_LOCATION}.rep.googleapis.com/v1/projects/$PROJECT_ID/locations/$ARMOR_LOCATION/templates"
  # (the malicious-URI filter is not offered in asia-southeast1; the local screen still flags javascript:/URLs)
  if ! api GET "$ARMOR/$ARMOR_TEMPLATE" >/dev/null 2>&1; then
    api POST "$ARMOR?templateId=$ARMOR_TEMPLATE" '{"filterConfig": {
      "piAndJailbreakFilterSettings": {"filterEnforcement": "ENABLED", "confidenceLevel": "MEDIUM_AND_ABOVE"},
      "sdpSettings": {"basicConfig": {"filterEnforcement": "ENABLED"}},
      "raiSettings": {"raiFilters": [
        {"filterType": "DANGEROUS", "confidenceLevel": "MEDIUM_AND_ABOVE"},
        {"filterType": "HARASSMENT", "confidenceLevel": "MEDIUM_AND_ABOVE"},
        {"filterType": "HATE_SPEECH", "confidenceLevel": "MEDIUM_AND_ABOVE"},
        {"filterType": "SEXUALLY_EXPLICIT", "confidenceLevel": "MEDIUM_AND_ABOVE"}]}}}' >/dev/null
  fi
  SEC_ENV=",LEDGERLENS_PRIVACY_PROVIDER=gcp,LEDGERLENS_DLP_LOCATION=$REGION,LEDGERLENS_DOCAI_PROVIDER=gcp,LEDGERLENS_DOCAI_LOCATION=$DOCAI_LOCATION"
  SEC_ENV="$SEC_ENV,LEDGERLENS_DOCAI_PROCESSOR_ID=$DOCAI_PROCESSOR_ID,LEDGERLENS_MODEL_ARMOR_PROVIDER=gcp,LEDGERLENS_MODEL_ARMOR_LOCATION=$ARMOR_LOCATION"
  SEC_ENV="$SEC_ENV,LEDGERLENS_MODEL_ARMOR_TEMPLATE=$ARMOR_TEMPLATE"
fi

AUTH_ENV=",LEDGERLENS_AUTH_MODE=$AUTH_MODE"
if [ "$AUTH_MODE" = "identity_platform" ]; then
  echo "== Identity Platform"
  api POST "https://identitytoolkit.googleapis.com/v2/projects/$PROJECT_ID/identityPlatform:initializeAuth" '{}' >/dev/null 2>&1 || true
  KEY_NAME=$(gcloud services api-keys list --filter="displayName=ledgerlens-web" --format="value(name)" | head -1)
  if [ -z "$KEY_NAME" ]; then
    gcloud services api-keys create --display-name=ledgerlens-web \
      --api-target=service=identitytoolkit.googleapis.com --api-target=service=securetoken.googleapis.com >/dev/null
    KEY_NAME=$(gcloud services api-keys list --filter="displayName=ledgerlens-web" --format="value(name)" | head -1)
  fi
  IDENTITY_API_KEY=$(gcloud services api-keys get-key-string "$KEY_NAME" --format="value(keyString)")
  AUTH_ENV="$AUTH_ENV,LEDGERLENS_IDENTITY_API_KEY=$IDENTITY_API_KEY"
fi

echo "== Cloud Run"
# The Dockerfile sits at the repo root (it builds the frontend and the backend), so --source . finds it.
gcloud run deploy "$SERVICE" --source . --region "$REGION" --platform managed --allow-unauthenticated --quiet \
  --service-account "$SA" \
  --cpu 1 --memory 2Gi --concurrency 8 --timeout 600 --min-instances "$MIN_INSTANCES" --max-instances 2 --cpu-boost \
  --set-env-vars "LEDGERLENS_STORAGE=gcp,LEDGERLENS_GCS_BUCKET=$BUCKET,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,LEDGERLENS_LLM_MODE=$LLM_MODE,LEDGERLENS_BUDGET_CAP_USD=$BUDGET_CAP_USD,LEDGERLENS_ENV=prod${SEC_ENV}${AUTH_ENV}" \
  --set-secrets "GOOGLE_API_KEY=gemini-api-key:latest,LEDGERLENS_TOKEN_SECRET=ledgerlens-token-secret:latest,LEDGERLENS_ADMIN_TOKEN=ledgerlens-admin-token:latest"

URL=$(gcloud run services describe "$SERVICE" --region "$REGION" --format 'value(status.url)')
echo "Cloud Run: $URL"
curl -fsS "$URL/api/health" && echo

echo "== Retention purge (daily, Cloud Scheduler)"
ADMIN_TOKEN=$(gcloud secrets versions access latest --secret=ledgerlens-admin-token)
if gcloud scheduler jobs describe ledgerlens-retention --location "$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs update http ledgerlens-retention --location "$REGION" --schedule "30 3 * * *" --time-zone "Asia/Singapore" \
    --uri "$URL/api/admin/retention/purge?dry_run=false" --http-method POST --update-headers "X-Admin-Token=$ADMIN_TOKEN" >/dev/null
else
  gcloud scheduler jobs create http ledgerlens-retention --location "$REGION" --schedule "30 3 * * *" --time-zone "Asia/Singapore" \
    --uri "$URL/api/admin/retention/purge?dry_run=false" --http-method POST --headers "X-Admin-Token=$ADMIN_TOKEN" >/dev/null
fi

# Budget alert (one-off): gcloud billing budgets create --billing-account=XXXX --display-name=ledgerlens --budget-amount=7USD --threshold-rule=percent=0.5 --threshold-rule=percent=0.9

# Firebase Hosting serves the same frontend; it calls the Cloud Run API directly (VITE_API_BASE) because Hosting
# rewrites time out after 60 s and a live extraction stage can take longer.
if command -v firebase >/dev/null 2>&1 && [ "${DEPLOY_FIREBASE:-0}" = "1" ]; then
  firebase projects:addfirebase "$PROJECT_ID" >/dev/null 2>&1 || true
  (cd frontend && npm ci && VITE_API_BASE="$URL" npm run build && firebase deploy --only hosting --project "$PROJECT_ID" --non-interactive)
fi
