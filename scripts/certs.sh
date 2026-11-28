#!/usr/bin/env bash
# make certs: write certs/ca-bundle.pem, the CA bundle every container trusts: the public roots that Python's certifi
# ships (the copy inside pip will do), plus EXTRA_CA_FILE from .env (your antivirus or corporate proxy root), if you set one.
set -euo pipefail
cd "$(dirname "$0")/.."
PYTHON="${PYTHON:-python3}"
mkdir -p certs
# certifi's bundle: from certifi itself, or the copy every pip carries
base=$($PYTHON -c "import certifi;print(certifi.where())" 2>/dev/null ||
       $PYTHON -c "from pip._vendor import certifi;print(certifi.where())")
cat "$base" > certs/ca-bundle.pem.tmp
extra=$(grep -E '^EXTRA_CA_FILE=' .env | cut -d= -f2- || true)
if [ -n "$extra" ]; then
  [ -f "$extra" ] || { echo "EXTRA_CA_FILE=$extra does not exist"; exit 1; }
  printf '\n' >> certs/ca-bundle.pem.tmp
  cat "$extra" >> certs/ca-bundle.pem.tmp
  echo "added EXTRA_CA_FILE to the bundle"
fi
mv certs/ca-bundle.pem.tmp certs/ca-bundle.pem
echo "certs/ca-bundle.pem: $(grep -c 'BEGIN CERTIFICATE' certs/ca-bundle.pem) certificates"
