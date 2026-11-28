#!/usr/bin/env bash
# make token: render .run/apisix/apisix.yaml from compose/apisix/apisix.yaml.tmpl with a fresh Google access token
# (about one hour), your project id and the three app keys from .env. APISIX reloads the file within seconds.
# The rendered file holds a live token: it is in .gitignore, and make down deletes it.
set -euo pipefail
cd "$(dirname "$0")/.."
get() { grep -E "^$1=" .env | cut -d= -f2-; }
mkdir -p .run/apisix
token=$(gcloud auth application-default print-access-token)
sed -e "s|__TOKEN__|${token}|g" -e "s|__PROJECT__|$(get GOOGLE_CLOUD_PROJECT)|g" \
    -e "s|__KEY_ASK_FERN__|$(get APISIX_KEY_ASK_FERN)|g" \
    -e "s|__KEY_CARDS_ASSISTANT__|$(get APISIX_KEY_CARDS_ASSISTANT)|g" \
    -e "s|__KEY_MORTGAGE_HELPER__|$(get APISIX_KEY_MORTGAGE_HELPER)|g" \
    compose/apisix/apisix.yaml.tmpl > .run/apisix/apisix.yaml.tmp
mv .run/apisix/apisix.yaml.tmp .run/apisix/apisix.yaml
echo "rendered .run/apisix/apisix.yaml at $(date -u +%H:%M:%S) UTC; the token lasts about an hour (run make token again)"
