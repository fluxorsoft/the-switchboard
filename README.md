# The Switchboard: the labs

The lab repository for **The Switchboard: Route, Guard and Pay for Every LLM Call with an AI Gateway: LiteLLM, MLflow
and Apache APISIX, on Any Cloud**.

Fernhollow Bank (invented) builds **Ask Fern**, a customer-help chatbot. Here you put three AI gateways in front of
Google's Gemini models, one at a time, on your own laptop: **LiteLLM**, the **MLflow AI Gateway** and **Apache APISIX**.
Each lab gives the gateway a job (keys, limits, fallbacks, caching, guardrails, logs, cost) and measures what happens.
Every command below was run, exactly as written, on 28 November 2026 (see [the live-test record](docs/live-test-2026-11-28.md)).

```bash
make env certs venv check      # once: secrets, CA bundle, Python, and a check of your Google Cloud setup
make litellm-up                # LiteLLM, PostgreSQL, Prometheus and Grafana (or mlflow-up, or apisix-up)
make lab CH=06 GW=litellm      # a chapter's lab; its output is saved in labs/ch06/litellm.out.txt
make down                      # stop everything (the records stay)
```

![The lab on your laptop](docs/diagrams/architecture.png)

## Contents

1. [What you need](#what-you-need)
2. [Google Cloud setup](#google-cloud-setup)
3. [Set up the lab](#set-up-the-lab)
4. [LiteLLM](#litellm)
5. [MLflow AI Gateway](#mlflow-ai-gateway)
6. [Apache APISIX](#apache-apisix)
7. [Keys, limits, fallbacks and guardrails](#keys-limits-fallbacks-and-guardrails)
8. [The labs, chapter by chapter](#the-labs-chapter-by-chapter)
9. [What a lab session costs](#what-a-lab-session-costs)
10. [Tear down](#tear-down)
11. [Troubleshooting](#troubleshooting)
12. [What is in this repository](#what-is-in-this-repository)

Everything here is invented: Fernhollow Bank, its teams and its customers. Every sort code, account number and card
number is fake (`00-00-00`, `00012345`, the test card `4111 1111 1111 1111`), and every email address uses example.com.

## What you need

| Tool | Version tested | Notes |
|---|---|---|
| Docker Engine and Compose | 29.9.3, Compose v5.7.1 | Docker Desktop on Windows and macOS. The largest set (LiteLLM's) needs about **2.2 GiB free** in Docker. |
| make | GNU make 4 | Windows: `winget install --id ezwinports.make -e --source winget`, then open a new Git Bash. |
| bash | Git Bash on Windows | Run every command from Git Bash (Windows) or a terminal (macOS, Linux). |
| Python | 3.11 or newer | Only for the lab scripts, in `.venv`. Set `PYTHON` in `.env` if yours is not `python3`. |
| Google Cloud CLI | any recent | `gcloud`, for your login and for APISIX's token. |
| A Google Cloud project | with billing | Vertex AI and Model Armor. A session costs a few US cents ([cost](#what-a-lab-session-costs)). |
| Disk | about 5 GB | For the images. |

The pinned versions are in [`versions.env`](versions.env): LiteLLM v1.111.0, MLflow 3.18.0, Apache APISIX 3.21.0,
PostgreSQL 16.11, Prometheus v3.16.0, Grafana 13.2.7, Redis 8.8.4 and Presidio analyzer 2.2.362.

## Google Cloud setup

The models are Google's own Gemini models on Vertex AI, called at list price:

| Alias | Model | Where | USD per 1M tokens in / out |
|---|---|---|---|
| `fern-fast` | gemini-3.5-flash-lite | global | 0.30 / 2.50 |
| `fern-backup` | gemini-3.1-flash-lite | global | 0.25 / 1.50 |
| `fern-embed` | gemini-embedding-001 | europe-west2 | 0.15 |

1. Pick or create a project, and enable the two APIs:

   ```bash
   gcloud config set project YOUR_PROJECT_ID
   gcloud services enable aiplatform.googleapis.com modelarmor.googleapis.com
   ```

2. Make your **Application Default Credentials** (ADC): one file with your own login, which LiteLLM and MLflow
   read. Nothing else is shared with the containers.

   ```bash
   gcloud auth application-default login
   ```

   The file is `~/.config/gcloud/application_default_credentials.json` on macOS and Linux, and
   `%APPDATA%\gcloud\application_default_credentials.json` on Windows. It holds a refresh token for your account:
   keep it private. The lab mounts **only this one file, read-only**, never the whole gcloud folder, and needs no
   service-account key file.

![How each gateway reaches Google Cloud](docs/diagrams/credentials.png)

## Set up the lab

From the repository folder, in Git Bash or a terminal:

```bash
make env
```

This writes `.env` from [`.env.example`](.env.example) and fills every lab secret with a random value. Now open `.env`
and set three lines:

```bash
GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID
ADC_FILE=C:/Users/you/AppData/Roaming/gcloud/application_default_credentials.json   # Windows; on macOS/Linux /home/you/.config/...
EXTRA_CA_FILE=           # empty, unless an antivirus or proxy inspects TLS (see Troubleshooting)
```

Then:

```bash
make certs      # certs/ca-bundle.pem: the CA bundle the containers trust
make venv       # .venv with the lab scripts' three packages
make check      # Chapter 4: Docker, memory, .env, ADC, the APIs, and one tiny call to Gemini
```

`make check` ends with `All checks passed`. Its output is in [`labs/ch04/lab.out.txt`](labs/ch04/lab.out.txt).

Only one gateway runs at a time: each `make *-up` stops the others. PostgreSQL, Prometheus and Grafana stay up and keep
their records across gateways.

## LiteLLM

```bash
make litellm-up
```

The first start takes about a minute (it creates its tables). `make litellm-up` then runs
[`scripts/litellm_setup.py`](scripts/litellm_setup.py), which makes Fernhollow's four teams (`customer-help`, `cards`,
`mortgages`, `platform`) and three app keys (`ask-fern`, `cards-assistant`, `mortgage-helper`), and saves the keys in
`.run/keys/litellm.json` (never committed). The config is [`compose/litellm/config.yaml`](compose/litellm/config.yaml).

The first call, as Ask Fern makes it:

```bash
KEY=$(python -c "import json;print(json.load(open('.run/keys/litellm.json'))['ask-fern'])")
curl -s http://127.0.0.1:4000/v1/chat/completions -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"model": "fern-fast", "max_tokens": 60, "messages": [{"role": "system", "content": "You are Fern, the help assistant of Fernhollow Bank."}, {"role": "user", "content": "What time does the Leeds branch open?"}]}'
make lab CH=06 GW=litellm
```

The admin UI is at <http://localhost:4000/ui> (user `admin`, password `LITELLM_UI_PASSWORD` from `.env`).

![The path of one call through LiteLLM](docs/diagrams/request-path-litellm.png)

## MLflow AI Gateway

```bash
make mlflow-up
```

This builds `switchboard-mlflow:3.18.0` (the MLflow image plus a PostgreSQL driver and the auth extra), starts the
tracking server with its gateway and with logins on, then runs [`scripts/mlflow_setup.py`](scripts/mlflow_setup.py):
three secrets with `auth_mode: default_chain` (the server's ADC; no key is stored), the endpoints `fern-fast` (falls
back to 3.1 Flash-Lite), `fern-backup`, `fern-embed` and `fern-broken`, and one MLflow user per app, each allowed to
use only its team's endpoints. The app passwords go to `.run/keys/mlflow.json`.

```bash
PW=$(python -c "import json;print(json.load(open('.run/keys/mlflow.json'))['ask-fern'])")
curl -s -u "ask-fern:$PW" http://127.0.0.1:5050/gateway/mlflow/v1/chat/completions -H "Content-Type: application/json" \
  -d '{"model": "fern-fast", "max_tokens": 60, "messages": [{"role": "system", "content": "You are Fern, the help assistant of Fernhollow Bank."}, {"role": "user", "content": "What time does the Leeds branch open?"}]}'
make lab CH=07 GW=mlflow
```

The MLflow UI is at <http://localhost:5050> (user `admin`, password `MLFLOW_ADMIN_PASSWORD`); the gateway is under
**AI Gateway**: Endpoints, Usage (with the Logs tab, one trace per call) and Budgets.

![The path of one call through MLflow](docs/diagrams/request-path-mlflow.png)

## Apache APISIX

APISIX cannot read ADC. `make apisix-up` first runs `make token`, which renders the route file
[`compose/apisix/apisix.yaml.tmpl`](compose/apisix/apisix.yaml.tmpl) into `.run/apisix/apisix.yaml` with a Google access
token from `gcloud auth application-default print-access-token`. The token lasts about an hour: run `make token` again
and APISIX reloads the file within seconds, with no restart. The rendered file is in `.gitignore`, and `make down`
deletes it.

```bash
make apisix-up
KEY=$(grep ^APISIX_KEY_ASK_FERN .env | cut -d= -f2)
curl -s http://127.0.0.1:9080/v1/chat/completions -H "apikey: $KEY" -H "Content-Type: application/json" \
  -d '{"model": "fern-fast", "max_tokens": 60, "messages": [{"role": "system", "content": "You are Fern, the help assistant of Fernhollow Bank."}, {"role": "user", "content": "What time does the Leeds branch open?"}]}'
make lab CH=08 GW=apisix
```

(If you changed `APISIX_PORT` in `.env`, use that port.) APISIX has no UI in its open-source image: its metrics are in
Grafana at <http://localhost:3000> (user `admin`, password `GRAFANA_ADMIN_PASSWORD`), dashboard **APISIX: LLM
metrics**. The dashboard **Fernhollow: bird's-eye view** shows every gateway's records on one page (Chapter 24).

![The path of one call through APISIX](docs/diagrams/request-path-apisix.png)

## Keys, limits, fallbacks and guardrails

| | LiteLLM | MLflow AI Gateway | Apache APISIX |
|---|---|---|---|
| **Keys** | a virtual key per app, in a team, with a list of aliases (`scripts/litellm_setup.py`) | an MLflow user per app with USE on its endpoints (`scripts/mlflow_setup.py`) | a key-auth consumer per app, in a consumer group per team (route file) |
| **Limits** | `rpm_limit` on `cards-assistant` (3 a minute), `tpm_limit` on team `mortgages` (2,000): `make lab CH=15 GW=litellm` | none (budgets only) | `limit-count` on group `cards` (3 a minute); `ai-rate-limiting` on `fern-metered` (300 tokens a minute) |
| **Budgets** | `max_budget` per key or team: `make lab CH=21 GW=litellm` | budget policies in USD per endpoint: `make lab CH=21 GW=mlflow` | none; cost from tokens x prices: `make lab CH=21 GW=apisix` |
| **Fallbacks** | `fern-fast` and `fern-broken` fall back to `fern-backup` (`router_settings`) | endpoint `fallback_config` | `ai-proxy-multi` priorities, `fallback_http_statuses: [404]` |
| **Guardrails** | `fern-pii` (Python, `compose/litellm/fern_guard.py`, always on) and `fern-armor` (Model Armor, per request) | an LLM judge: `make mlflow-judge`, `make mlflow-judge-remove` | the Lua check and `ai-prompt-guard` (plugin config `fern-guard`) |

`fern-broken` is broken on purpose: it asks for Gemini 3.5 Flash-Lite in us-central1, where it is not served, so Vertex
answers 404 and the gateway must fall back. Model Armor needs its template: `make armor-create` before Chapter 16, and
`make armor-delete` when you are done.

## The labs, chapter by chapter

Run `make lab CH=nn GW=litellm` (or `mlflow`, or `apisix`) with that gateway up. Labs with no gateway take no `GW`.
Each run saves its output next to the script, as `labs/chNN/<gateway>.out.txt` (or `lab.out.txt`); the files in this
repository are the outputs of the live test.

![The lab map](docs/diagrams/lab-map.png)

| Ch. | Lab | Gateways | What it shows |
|---|---|---|---|
| 1 | `labs/ch01` | none | the real `make help` |
| 3 | `labs/ch03` | none | licence files at the LiteLLM tag; no response cache in MLflow 3.18.0's code |
| 4 | `labs/ch04` (`make check`) | none | your setup, and one tiny Gemini call |
| 5 | `labs/ch05` | none | Ask Fern v0 straight to Gemini: request and response, tokens, a three-turn chat, temperature, streaming, embeddings, and seven problems measured |
| 6 | `labs/ch06` | L | the first calls through LiteLLM; one call stopped at each check (401, 403, 429, 400) and one that passes |
| 7 | `labs/ch07` | M | the MLflow AI Gateway: secrets with no key, endpoints, users |
| 8 | `labs/ch08` | A | APISIX: routes by alias, consumers, the token in the route file |
| 9 | `labs/ch09` | L M A | the same five calls through each; [`feature-table.md`](labs/ch09/feature-table.md) |
| 10 | `labs/ch10` | L M A | a model failing on purpose and the fallback; weighted load balancing |
| 11 | `labs/ch11` | L M A | timeouts, retries, streaming against waiting |
| 12 | `labs/ch12` | L A | caching, and why it is wrong for one customer's data |
| 13 | `labs/ch13` | none | the OWASP Top 10 for LLM applications against Ask Fern v0 |
| 14 | `labs/ch14` | L M A | keys and teams, blocking, rotation, expiry |
| 15 | `labs/ch15` | L A (M says why not) | request and token limits, and the 429 |
| 16 | `labs/ch16` | none, L, A | Model Armor, Presidio (`make presidio-up`) and your own check on the same 12 prompts; then through a gateway |
| 17 | `labs/ch17` | L M A | your own guardrail in each gateway, in and out, streamed too |
| 18 | `labs/ch18` | L M A | the gateway's own security checklist, cosign included |
| 19 | `labs/ch19` | L M A | what each gateway records, and whether it keeps prompt text |
| 20 | `labs/ch20` | L M A | who asked what, one id through a fallback, guardrail verdicts, records that survive a rebuild |
| 21 | `labs/ch21` | L M A | spend per team and app, budgets, the cost of each lab, a forecast |
| 24 | `labs/ch24` | L | traffic from three teams, and the bird's-eye dashboard's numbers |
| 25 | `labs/ch25` | L M A | a ten-question golden set, as each model |

Chapters 2, 22 and 23 have no lab of their own (Chapter 2's examples come from Chapter 5's lab).

## What a lab session costs

Measured on 28 November 2026, at list prices: every lab once through all three gateways, with re-runs, cost about
**USD 0.06** (LiteLLM's records USD 0.015, MLflow's USD 0.008, APISIX's USD 0.007, direct calls about USD 0.03). The
Model Armor checks stayed inside its free tier (2 million tokens a month). One Ask Fern answer costs about USD 0.00008.
The details, per lab, are in [the live-test record](docs/live-test-2026-11-28.md) and `make lab CH=21 GW=litellm`.

Nothing in the cloud keeps running between sessions: the only cloud resource the labs create is the Model Armor
template, which costs nothing while unused. Delete it with `make armor-delete`.

## Tear down

```bash
make armor-delete   # the Model Armor template
make down           # stop and remove the containers; PostgreSQL, Prometheus and Grafana data stay in their volumes
make purge          # the same, and delete every switchboard volume and the saved keys (all records)
```

The images stay; remove them with `docker image rm` if you need the space. Run `make purge` too if you ever make a new
`.env`: PostgreSQL keeps the password it was first started with.

## Troubleshooting

**`CERTIFICATE_VERIFY_FAILED`, `unable to get local issuer certificate`** (pip, the lab scripts, the gateways' calls
to Google). An antivirus (AVG, Avast and others) or a corporate proxy is inspecting TLS with its own root certificate.
Export your machine's roots and add them to the bundle:

```bash
powershell -ExecutionPolicy Bypass -File scripts/export-windows-roots.ps1     # Windows: writes certs/windows-roots.pem
security find-certificate -a -p /Library/Keychains/System.keychain > certs/mac-roots.pem   # macOS
```

then set `EXTRA_CA_FILE` in `.env` to that file and run `make certs` again (and `make venv` if pip failed). For gcloud
itself: `gcloud config set core/custom_ca_certs_file PATH`.

**`ModuleNotFoundError: No module named 'pip'` or no `python3`** during `make certs` or `make venv`: set `PYTHON` in
`.env` to a full Python 3.11 or newer (for example `PYTHON=py -3.12` on Windows).

**A port is taken** (`Bind for 127.0.0.1:9080 failed`): set `LITELLM_PORT`, `MLFLOW_PORT`, `APISIX_PORT`,
`PROMETHEUS_PORT` or `GRAFANA_PORT` in `.env`, and run the `make *-up` again.

**Containers stop or the machine slows down**: run `make status`. Each container has a memory limit (LiteLLM 1.5 GiB,
MLflow 768 MiB, APISIX 384 MiB, PostgreSQL 256 MiB, Grafana 320 MiB, Prometheus 160 MiB, Presidio 1.25 GiB). Run one
gateway at a time and stop other heavy containers.

**LiteLLM: `password authentication failed`** after a new `.env`: run `make purge`, then `make litellm-up`.

**LiteLLM: 429 "No deployments available ... cooldown"**: after failures LiteLLM rests a deployment for a few seconds.
Wait and try again; this is how `fern-broken` behaves when its fallback is switched off.

**LiteLLM spend shows 0 for a new key**: spend is written in batches, about a minute later.

**MLflow: `requires the Flask-WTF package`**: the image was built without the auth extra; run `make mlflow-up` again
(it rebuilds from [`compose/mlflow/Dockerfile`](compose/mlflow/Dockerfile)).

**MLflow judge: `Invalid Host header`** or `You are not authenticated`: the judge calls the gateway from inside the
server. `compose/mlflow.yaml` sets `MLFLOW_GATEWAY_URI` and the `fern-judge` user for it; keep both.

**APISIX: 401 from Google, or `token expired` in `make logs C=apisix`**: the token in the route file is over an hour
old. Run `make token`.

**APISIX: 404 `Route Not Found`**: the `model` in the request is not one of the aliases in the route file.

## What is in this repository

| Path | What it is |
|---|---|
| `compose/base.yaml` | PostgreSQL, Prometheus, Grafana (shared) |
| `compose/litellm.yaml`, `compose/litellm/` | LiteLLM, its config and Fernhollow's Python guardrail |
| `compose/mlflow.yaml`, `compose/mlflow/` | MLflow with its AI Gateway, the image's Dockerfile, the users file |
| `compose/apisix.yaml`, `compose/apisix/` | APISIX and Redis, APISIX's config and the route file template |
| `compose/presidio.yaml` | Presidio's analyzer (Chapter 16) |
| `compose/prometheus/`, `compose/grafana/` | scrape config; data sources and the two dashboards |
| `compose/model-armor/template.json` | the Model Armor template (`make armor-create`) |
| `scripts/` | env, certs, token, setup and dashboard scripts |
| `labs/common/fern.py` | Ask Fern's system prompt, the story's prompts, the three gateways, prices |
| `labs/chNN/` | each chapter's lab and its live output |
| `docs/diagrams/` | draw.io diagrams and their PNGs |
| `docs/live-test-2026-11-28.md` | the live test: commands, outputs, timings, failures, fixes, cost |

Licensed under the Apache License 2.0 ([LICENSE](LICENSE)).
