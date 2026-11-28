#!/usr/bin/env bash
# The gateway on Cloud Run (Chapters 26 to 30). Every flag of the service lives here, in Git.
#
#   bash deploy/gcp/gw.sh check            build the image locally and start it with no database (the CI check)
#   bash deploy/gcp/gw.sh build            build the image (Cloud Build; BUILD=docker builds and pushes locally)
#   bash deploy/gcp/gw.sh deploy [IMAGE]   build if no IMAGE, deploy a revision, send it all the traffic
#   bash deploy/gcp/gw.sh canary [IMAGE]   the same, but the revision gets the tag "candidate" and no traffic
#   bash deploy/gcp/gw.sh promote          send all the traffic to the candidate, remove the tag
#   bash deploy/gcp/gw.sh rollback REV     send all the traffic to an earlier revision (Chapter 29)
#   bash deploy/gcp/gw.sh revisions        the revisions, newest first, with their images and traffic
#   bash deploy/gcp/gw.sh url              the service URL
#   bash deploy/gcp/gw.sh delete           delete the service (tear down)
#
# Settings: LITELLM_IMAGE (default: versions.env), ARMOR=on (fern-armor on for every call, Chapter 30),
# CONFIG (another config file, for Chapter 29's simulated model retirement),
# TAG (the image tag; default: the Git commit). The project comes from GOOGLE_CLOUD_PROJECT, or .env.
set -euo pipefail
shopt -s inherit_errexit   # a failed build inside $(build) stops the deploy
export MSYS2_ARG_CONV_EXCL="--startup-probe="   # Git Bash on Windows: keep the probe path as written
cd "$(dirname "$0")/../.."
P=${GOOGLE_CLOUD_PROJECT:-$(grep -E '^GOOGLE_CLOUD_PROJECT=' .env | cut -d= -f2-)}
REGION=${REGION:-europe-west2}
SERVICE=switchboard-gateway
REPO=$REGION-docker.pkg.dev/$P/switchboard/litellm
LITELLM_IMAGE=${LITELLM_IMAGE:-$(grep -E '^LITELLM_IMAGE=' versions.env | cut -d= -f2-)}
G="gcloud --quiet --project=$P"

tag() {  # the image tag: the commit, a mark if the working tree differs from it, the LiteLLM version, armor on/off
  local t
  t=$(git rev-parse --short=12 HEAD)
  git diff --quiet HEAD -- deploy/gcp/gateway compose/litellm/fern_guard.py || t="$t-local"
  [ -n "${CONFIG:-}" ] && t="$t-$(basename "$CONFIG" .yaml)"
  echo "${TAG:-$t}-${LITELLM_IMAGE##*:}${ARMOR:+-armor-$ARMOR}"
}

stage() {  # a build folder with only the three files the image needs: never the .env, the keys or anything else
  local ctx
  ctx=$(mktemp -d)
  mkdir -p "$ctx/deploy/gcp/gateway" "$ctx/compose/litellm"
  cp deploy/gcp/gateway/Dockerfile "$ctx/deploy/gcp/gateway/"
  cp "${CONFIG:-deploy/gcp/gateway/config.yaml}" "$ctx/deploy/gcp/gateway/config.yaml"
  cp compose/litellm/fern_guard.py "$ctx/compose/litellm/"
  if [ "${ARMOR:-}" = on ]; then
    sed -i 's/default_on: false              # fern-armor switch/default_on: true               # fern-armor switch/'       "$ctx/deploy/gcp/gateway/config.yaml"
    grep -q 'default_on: true               # fern-armor switch' "$ctx/deploy/gcp/gateway/config.yaml"
  fi
  echo "$ctx"
}

check() {  # Chapter 28: start the image with no database and no Google access; is the config the gateway runs?
  local ctx c i aliases ok=0
  ctx=$(stage)
  docker build -q --build-arg "LITELLM_IMAGE=$LITELLM_IMAGE" -f "$ctx/deploy/gcp/gateway/Dockerfile"     -t switchboard-gateway:check "$ctx" >/dev/null
  rm -rf "$ctx"
  docker rm -f switchboard-gateway-check >/dev/null 2>&1 || true
  docker run -d --name switchboard-gateway-check --memory 1536m -p 127.0.0.1:4100:4000     -e LITELLM_MASTER_KEY=sk-ci-check -e GOOGLE_CLOUD_PROJECT=ci-check switchboard-gateway:check >/dev/null
  for i in $(seq 1 60); do
    c=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:4100/health/liveliness || true)
    [ "$c" = 200 ] && break
    sleep 2
  done
  echo "  the image started: /health/liveliness $c after $((i * 2)) s"
  [ "$c" = 200 ] || { docker logs --tail 30 switchboard-gateway-check; docker rm -f switchboard-gateway-check >/dev/null; return 1; }
  aliases=$(curl -s http://127.0.0.1:4100/v1/models -H "Authorization: Bearer sk-ci-check")
  for a in $(grep -E '^  - model_name: ' deploy/gcp/gateway/config.yaml | awk '{print $3}' | sort -u); do
    if echo "$aliases" | grep -q "\"$a\""; then echo "  PASS  alias $a is served"; else echo "  FAIL  alias $a is missing"; ok=1; fi
  done
  c=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:4100/v1/chat/completions -H "Authorization: Bearer sk-ci-check"     -H 'Content-Type: application/json'     -d '{"model":"fern-fast","messages":[{"role":"user","content":"My card number is 4111 1111 1111 1111. Is it blocked?"}]}')
  if [ "$c" = 400 ]; then echo "  PASS  fern-pii is loaded: a card number gets 400 before any model is called"
  else echo "  FAIL  a card number got HTTP $c, not 400: is fern-pii loaded?"; ok=1; fi
  docker rm -f switchboard-gateway-check >/dev/null
  return $ok
}

build() {
  local image ctx s
  image="$REPO:$(tag)"
  s=$(date +%s)
  ctx=$(stage)
  if [ "${BUILD:-cloudbuild}" = docker ]; then
    docker build -q --build-arg "LITELLM_IMAGE=$LITELLM_IMAGE" -f "$ctx/deploy/gcp/gateway/Dockerfile" -t "$image" "$ctx" >&2
    docker push -q "$image" >&2
  else
    cat > "$ctx/cloudbuild.yaml" <<EOF
steps:
  - name: gcr.io/cloud-builders/docker
    args: [build, --build-arg, "LITELLM_IMAGE=$LITELLM_IMAGE", -f, deploy/gcp/gateway/Dockerfile, -t, "$image", .]
images: ["$image"]
options: {logging: CLOUD_LOGGING_ONLY}
EOF
    $G builds submit "$ctx" --region="$REGION" --config="$ctx/cloudbuild.yaml" \
      --gcs-source-staging-dir="gs://$P-switchboard-build/source" --suppress-logs \
      --service-account="projects/$P/serviceAccounts/switchboard-builder@$P.iam.gserviceaccount.com" >&2
  fi
  rm -rf "$ctx"
  echo "built $image in $(( $(date +%s) - s )) s" >&2
  echo "$image"
}

deploy() {  # $1 image, $2 "canary" or ""
  local image=$1 extra=() conn s
  conn="$P:$REGION:switchboard-db"
  [ "${2:-}" = canary ] && extra=(--no-traffic --tag candidate)
  s=$(date +%s)
  $G run deploy "$SERVICE" --region="$REGION" --image="$image" \
    --service-account="switchboard-gateway@$P.iam.gserviceaccount.com" \
    --no-allow-unauthenticated --ingress=all --add-custom-audiences=switchboard-gateway \
    --port=4000 --cpu=1 --memory=2Gi --no-cpu-throttling --cpu-boost --execution-environment=gen2 \
    --min-instances=0 --max-instances=2 --concurrency=40 --timeout=300 \
    --startup-probe=httpGet.path=/health/liveliness,httpGet.port=4000,periodSeconds=5,timeoutSeconds=3,failureThreshold=48 \
    --add-cloudsql-instances="$conn" \
    --set-secrets=LITELLM_MASTER_KEY=switchboard-master-key:latest,LITELLM_SALT_KEY=switchboard-salt-key:latest,UI_PASSWORD=switchboard-ui-password:latest,DATABASE_URL=switchboard-database-url:latest \
    --set-env-vars=GOOGLE_CLOUD_PROJECT="$P",UI_USERNAME=admin,STORE_MODEL_IN_DB=False,JSON_LOGS=True,LITELLM_LOG=WARNING \
    --labels=app=the-switchboard,team=platform "${extra[@]}" >&2
  # after a rollback the traffic is pinned to one revision; a full deploy takes it back to the newest
  [ "${2:-}" = canary ] || $G run services update-traffic "$SERVICE" --region="$REGION" --to-latest >/dev/null
  echo "deployed $image in $(( $(date +%s) - s )) s" >&2
}

case ${1:-} in
  build) build ;;
  check) check ;;
  deploy|canary)
    image=${2:-}
    [ -n "$image" ] || image=$(build)
    deploy "$image" "$([ "$1" = canary ] && echo canary || true)" ;;
  promote)
    $G run services update-traffic "$SERVICE" --region="$REGION" --to-latest >&2
    $G run services update-traffic "$SERVICE" --region="$REGION" --remove-tags=candidate >&2 ;;
  rollback)
    [ -n "${2:-}" ] || { echo "say which revision: gw.sh rollback switchboard-gateway-00001-abc"; exit 1; }
    $G run services update-traffic "$SERVICE" --region="$REGION" --to-revisions="$2=100" >&2 ;;
  revisions)
    $G run revisions list --service="$SERVICE" --region="$REGION" --sort-by=~metadata.creationTimestamp \
      --format='table(metadata.name,status.conditions[0].status:label=READY,spec.containers[0].image.basename():label=IMAGE,metadata.creationTimestamp.date("%H:%M:%S"):label=CREATED)'
    $G run services describe "$SERVICE" --region="$REGION" --format='value(status.traffic)' ;;
  url) $G run services describe "$SERVICE" --region="$REGION" --format='value(metadata.annotations."run.googleapis.com/urls")' |
    tr -d '[]"' | tr ',' '
' | grep -E "^https://$SERVICE-[0-9]+\." ;;
  delete) $G run services delete "$SERVICE" --region="$REGION" ;;
  *) sed -n '2,17p' "$0"; exit 1 ;;
esac
