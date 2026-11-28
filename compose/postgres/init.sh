#!/bin/bash
# First start only: create the gateways' databases and the read-only role Grafana uses.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d postgres <<SQL
CREATE DATABASE litellm;
CREATE DATABASE mlflow;
CREATE ROLE grafana_reader LOGIN PASSWORD '${GRAFANA_READER_PASSWORD}';
GRANT CONNECT ON DATABASE litellm, mlflow TO grafana_reader;
SQL
for db in litellm mlflow; do
  psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$db" <<SQL
GRANT USAGE ON SCHEMA public TO grafana_reader;
ALTER DEFAULT PRIVILEGES FOR ROLE ${POSTGRES_USER} IN SCHEMA public GRANT SELECT ON TABLES TO grafana_reader;
SQL
done
