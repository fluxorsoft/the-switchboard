#!/usr/bin/env bash
# make env: copy .env.example to .env and replace every change-me with a random value. Keeps an existing .env.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then echo ".env already exists: leaving it as it is"; exit 0; fi
rand() { python -c "import secrets;print(secrets.token_urlsafe(24))"; }
while IFS= read -r line; do
  case "$line" in
    *=sk-change-me) echo "${line%%=*}=sk-$(rand)" ;;
    *=change-me)    echo "${line%%=*}=$(rand)" ;;
    *)              echo "$line" ;;
  esac
done < .env.example > .env
echo "wrote .env with random lab secrets. Now set GOOGLE_CLOUD_PROJECT and ADC_FILE in it (and EXTRA_CA_FILE if needed)."
