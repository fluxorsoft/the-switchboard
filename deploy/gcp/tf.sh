#!/usr/bin/env bash
# Terraform for Chapter 26, with the project id from .env:  bash deploy/gcp/tf.sh init | plan | apply | destroy | output
#
# It runs your own terraform (1.8 or newer). Set TF_DOCKER=1 in .env to run hashicorp/terraform:1.8.4 in Docker
# instead (for a laptop whose antivirus breaks terraform's local plugin connection): the container gets only your
# ADC file (read-only), the CA bundle and this folder, never the gcloud folder.
set -euo pipefail
cd "$(dirname "$0")/../.."
GOOGLE_CLOUD_PROJECT=$(grep -E '^GOOGLE_CLOUD_PROJECT=' .env | cut -d= -f2-)
ADC_FILE=$(grep -E '^ADC_FILE=' .env | cut -d= -f2-)
TF_DOCKER=$(grep -E '^TF_DOCKER=' .env | cut -d= -f2- || true)
export TF_VAR_project_id="$GOOGLE_CLOUD_PROJECT" TF_IN_AUTOMATION=1 TF_INPUT=0
cmd=$1; shift
case $cmd in apply|destroy) set -- "$cmd" -auto-approve "$@" ;; *) set -- "$cmd" "$@" ;; esac
if [ "${TF_DOCKER:-0}" = 1 ]; then
  here=$(pwd -W 2>/dev/null || pwd)
  MSYS_NO_PATHCONV=1 docker run --rm --name switchboard-terraform --memory 512m \
    -v "$here/deploy/gcp/terraform:/tf" -v "$ADC_FILE:/adc.json:ro" -v "$here/certs/ca-bundle.pem:/ca.pem:ro" \
    -e SSL_CERT_FILE=/ca.pem -e GOOGLE_APPLICATION_CREDENTIALS=/adc.json -e TF_VAR_project_id -e TF_IN_AUTOMATION \
    -e TF_INPUT -e TF_CLI_ARGS=-no-color -w /tf hashicorp/terraform:1.8.4 "$@"
else
  terraform -chdir=deploy/gcp/terraform "$@"
fi
