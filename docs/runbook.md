# Runbook: Fernhollow's AI gateway on Google Cloud

The gateway is LiteLLM on Cloud Run (`switchboard-gateway`, europe-west2) with its records in Cloud SQL
(`switchboard-db`). It is owned by the `platform` team. Everything here was run live in Chapter 29
(`labs/ch29/run.out.txt`); the commands are the ones that worked.

## Who to tell

| Who | When |
|---|---|
| the platform engineer on call (`platform-team@example.com`) | always: they own the gateway |
| the head of customer help | Ask Fern is slow, wrong or down |
| information security | a key may have leaked, or an attack is under way |
| the risk team | answers went out that should not have, or records are missing |

## The four commands you need

```bash
bash deploy/gcp/gw.sh revisions          # what runs, what ran before, which revision has the traffic
python deploy/gcp/smoke.py               # seven checks on the live service (PASS or FAIL, exit 1 on any FAIL)
python labs/ch29/probe.py 10             # version, database, and ten Ask Fern calls: who answered, fallbacks, errors
bash deploy/gcp/gw.sh rollback REVISION  # all the traffic to an earlier revision, in seconds, with no build
```

A rollback moves traffic to an image that is already built and was already tested, so it is the first move for
anything that started with a deploy. It never needs a pull request; the fix that follows does.

## Incidents

### Answers come from fern-backup (a model retired, or fern-fast failing)

Signs: `probe.py` shows `answered by {'fern-backup': ...}` and every call needed a fallback; the smoke test FAILs
"fern-fast answers by itself"; spend rows by model group move to `fern-backup`; responses carry
`x-litellm-attempted-fallbacks: 1`. Cloud Logging shows **nothing**: at `LITELLM_LOG=WARNING`, LiteLLM writes no
line for a fallback that worked (Chapter 29), so alert on the spend rows or a scheduled smoke test, not on log
lines. Customers still get answers, from the other model.

1. If a deploy just happened: `gw.sh rollback` to the revision before it, then `smoke.py`.
2. If no deploy happened, Google may have retired or moved the model: check the model's page and the
   retirement date. Change `model:` for `fern-fast` in `deploy/gcp/gateway/config.yaml` to the replacement, add its
   price to `deploy/gcp/checks/validate_config.py` and `labs/common/fern.py`, and send it through the pull request
   and `gateway-deploy`. The checks refuse a model with no price on file.
3. Run Chapter 25's golden set against the new model before the deploy, not after.

### Every call fails (5xx, or 403 for every app)

1. `gw.sh revisions`: is the serving revision Ready? If a deploy just happened, roll back.
2. 403 with no LiteLLM message: Cloud Run refused the caller. Check the app has `roles/run.invoker` and sends
   its ID token in `X-Serverless-Authorization`.
3. 401 "Invalid API key" for every app: LiteLLM cannot read its keys. `probe.py` shows `database` not connected:
   see the next section.
4. 429 from Vertex AI for every call: the project's quota. Ask the platform owner to request more, and lower
   the apps' `rpm_limit` meanwhile.

### The database is unreachable

Signs: readiness `database` not `connected`, 401s for valid keys, startup logs with `P1001`. Check the instance is
RUNNABLE (`gcloud sql instances describe switchboard-db`), the gateway account still has `roles/cloudsql.client`,
and the `switchboard-database-url` secret names the socket twice (`%2Fcloudsql%2F...` as the host and `?host=`):
LiteLLM v1.111.0's migration lock drops `?host=`.

### A key leaked

Block it at once (`POST /key/block` with the master key), make a new key for the same app and team, give it to the
app's owner, delete the old one (`/key/regenerate` is Enterprise only: Chapter 14). Read the key's spend rows for
what it was used for. If the master key leaked: add a new version of `switchboard-master-key`, deploy a revision
(it reads the secret at start), and disable the old version.

### A budget stopped an app (422 "Budget has been exceeded")

This is the control working. Tell the app's team; raise `max_budget` only with the FinOps analyst's agreement.

### A guardrail blocks good questions

Read the blocked rows (`status failure`, error 400, `guardrail_information`). For fern-pii, fix the pattern in
`compose/litellm/fern_guard.py` with a test case and send it through the pipeline. For Model Armor, lower the
filter's confidence level in the template, not the whole guardrail.

## Changes

### An upgrade of LiteLLM

1. Read the release notes from the version you run to the new one, especially database migrations.
2. Change `LITELLM_IMAGE` in `versions.env` and the `ARG` default in `deploy/gcp/gateway/Dockerfile` (the checks
   insist they match), in a pull request.
3. `gateway-deploy` builds it, deploys a candidate with no traffic, runs the smoke test, then moves the traffic.
4. Keep the previous revision: it is your rollback. LiteLLM migrates the database forward when the new version
   starts; the old version started again against it in Chapter 29 and served normally (it logs a warning about
   migrations it does not know). Test that on your own data before you rely on it.

### A config change

Pull request, `gateway-checks` green on the pull request and on main, then `gateway-deploy` (Chapter 28). Never
`gw.sh deploy` from a laptop except to roll back in an incident; write down why in the incident notes.

## After an incident

Write down: when it started, how it was seen (which signal), what was done, when it ended, what it cost, and the
change that stops it happening again. The risk team keeps the notes with the spend rows of the period.
