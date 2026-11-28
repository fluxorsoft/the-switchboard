# The Switchboard labs. Run "make" for the list. On Windows, run make from Git Bash (README, What you need).
#
#   make env certs venv check     once: secrets, Python, the CA bundle, and a check of your Google Cloud setup
#   make litellm-up               LiteLLM, PostgreSQL, Prometheus and Grafana (or mlflow-up, or apisix-up)
#   make lab CH=06 GW=litellm     run a chapter's lab; its output is saved in labs/ch06/
#   make down                     stop everything (the records stay); make purge deletes them too
#
# Only one gateway runs at a time: each *-up stops the other gateways (--remove-orphans).

SHELL := bash
.DEFAULT_GOAL := help

-include .env
export

PYTHON ?= python3
ifeq ($(OS),Windows_NT)
  PY := .venv/Scripts/python
else
  PY := .venv/bin/python
endif
export PY PYTHON

COMPOSE := docker compose -p switchboard --env-file .env -f compose/base.yaml
ALL     := $(COMPOSE) -f compose/litellm.yaml -f compose/mlflow.yaml -f compose/apisix.yaml -f compose/presidio.yaml

.PHONY: help env venv certs check litellm-up mlflow-up apisix-up presidio-up token down purge status logs lab \
	armor-create armor-delete stats

help:  ## this list
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-15s %s\n", $$1, $$2}'

env:  ## write .env from .env.example with random lab secrets (keeps an existing .env)
	bash scripts/new-env.sh

certs:  ## write certs/ca-bundle.pem: public roots, plus EXTRA_CA_FILE if set (run it before make venv)
	bash scripts/certs.sh

venv: certs/ca-bundle.pem  ## make .venv with the lab's Python packages (Python 3.11 or newer)
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -q --cert certs/ca-bundle.pem -r requirements.txt

certs/ca-bundle.pem:
	bash scripts/certs.sh

check:  ## Chapter 4: check Docker, memory, gcloud, your ADC file, the project and its APIs
	$(PY) labs/ch04/lab.py

.run/secrets/litellm-metrics.key: .env
	@mkdir -p .run/secrets
	@printf '%s' "$(LITELLM_MASTER_KEY)" > $@

litellm-up: .run/secrets/litellm-metrics.key  ## start LiteLLM (port 4000) with PostgreSQL, Prometheus, Grafana
	$(COMPOSE) -f compose/litellm.yaml up -d --wait --remove-orphans
	$(PY) scripts/litellm_setup.py

mlflow-up: .run/secrets/litellm-metrics.key  ## start MLflow with its AI Gateway (port 5050)
	$(COMPOSE) -f compose/mlflow.yaml build
	$(COMPOSE) -f compose/mlflow.yaml up -d --wait --remove-orphans
	$(PY) scripts/mlflow_setup.py

apisix-up: .run/secrets/litellm-metrics.key token  ## start APISIX (port 9080) and Redis
	$(COMPOSE) -f compose/apisix.yaml up -d --wait --remove-orphans

presidio-up: .run/secrets/litellm-metrics.key  ## Chapter 16: Presidio's analyzer alone (port 5002), no gateway
	$(COMPOSE) -f compose/presidio.yaml up -d --wait --remove-orphans

token:  ## APISIX: render its route file with a fresh Google access token (lasts about an hour)
	bash scripts/apisix-token.sh

lab:  ## run one chapter's lab: make lab CH=10 GW=litellm (GW only where the lab needs a gateway)
	@[ -n "$(CH)" ] || { echo 'Say which chapter: make lab CH=10 GW=litellm'; exit 1; }
	@f=labs/ch$(CH)/lab.py; [ -f $$f ] || { echo "no lab in labs/ch$(CH)"; exit 1; }; \
	out=labs/ch$(CH)/$(if $(GW),$(GW),lab).out.txt; \
	PYTHONIOENCODING=utf-8 $(PY) -u $$f $(GW) 2>&1 | tee $$out; \
	exit $${PIPESTATUS[0]}

mlflow-judge:  ## Chapter 17: add the LLM-judge guardrail to MLflow's fern-fast (mlflow-judge-remove takes it off)
	@MSYS_NO_PATHCONV=1 docker run --rm --name switchboard-mlflow-client --network switchboard-net --memory 512m 		-e MLFLOW_TRACKING_URI=http://switchboard-mlflow:5000 -e MLFLOW_TRACKING_USERNAME=admin 		-e MLFLOW_TRACKING_PASSWORD=$(MLFLOW_ADMIN_PASSWORD) -v "$(CURDIR)/labs/ch17:/lab:ro" 		switchboard-mlflow:3.18.0 python /lab/mlflow_judge.py

mlflow-judge-remove:
	@MSYS_NO_PATHCONV=1 docker run --rm --name switchboard-mlflow-client --network switchboard-net --memory 512m 		-e MLFLOW_TRACKING_URI=http://switchboard-mlflow:5000 -e MLFLOW_TRACKING_USERNAME=admin 		-e MLFLOW_TRACKING_PASSWORD=$(MLFLOW_ADMIN_PASSWORD) -v "$(CURDIR)/labs/ch17:/lab:ro" 		switchboard-mlflow:3.18.0 python /lab/mlflow_judge.py remove

armor-create:  ## Chapter 16: create the Model Armor template switchboard-fern (europe-west2)
	$(PY) labs/ch16/armor.py create

armor-delete:  ## Chapter 16: delete it again
	$(PY) labs/ch16/armor.py delete

status:  ## what is running, and how much memory each container uses
	@docker ps --filter name=switchboard --format 'table {{.Names}}\t{{.Status}}\t{{.Ports}}'
	@docker stats --no-stream --format 'table {{.Name}}\t{{.MemUsage}}' $$(docker ps -q --filter name=switchboard)

logs:  ## follow one container's log: make logs C=litellm
	docker logs -f --tail 50 switchboard-$(C)

down:  ## stop and remove the containers (PostgreSQL, Prometheus and Grafana data stay); delete the rendered token
	$(ALL) down --remove-orphans
	rm -f .run/apisix/apisix.yaml

purge:  ## the same as down, and delete every switchboard volume (all records, metrics and dashboards)
	$(ALL) down -v --remove-orphans
	rm -rf .run/apisix .run/keys

# ---- Part 7: the gateway on Google Cloud (Chapters 26 to 30). README, Part 7. ----------------------------------
.PHONY: cloud-up cloud-check cloud-smoke cloud-lab cloud-down

cloud-up:  ## Chapter 26: Terraform, build, deploy, teams and keys, measure (about USD 0.11 an hour until cloud-down)
	bash labs/ch26/run.sh

cloud-check:  ## Chapter 28: the checks the pull request runs (yamllint, the rules, the image starts)
	$(PY) -m yamllint -c .yamllint.yaml deploy/gcp/gateway/config.yaml .github/workflows
	$(PY) deploy/gcp/checks/validate_config.py
	GOOGLE_CLOUD_PROJECT=ci-check bash deploy/gcp/gw.sh check

cloud-smoke:  ## the smoke test on the live cloud gateway
	PYTHONIOENCODING=utf-8 $(PY) deploy/gcp/smoke.py

cloud-lab:  ## Chapter 29 or 30 on the cloud gateway: make cloud-lab CH=29
	@[ -n "$(CH)" ] || { echo 'Say which chapter: make cloud-lab CH=29'; exit 1; }
	bash labs/ch$(CH)/run.sh 2>&1 | $(PY) scripts/scrub.py | tee labs/ch$(CH)/run.out.txt

cloud-down:  ## tear down everything Part 7 made, and list what is left
	bash deploy/gcp/teardown.sh
