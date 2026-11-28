"""Chapter 17, MLflow: an LLM-judge guardrail on the fern-fast endpoint (MLflow will not run your own code as a
gateway guardrail; a judge made with make_judge is the open-source way in 3.18.0).

Run by make mlflow-judge, inside a short-lived container from the MLflow image, as the admin user:
  - makes a judge that asks fern-backup (through this same gateway) "does this request hold an account or card number?"
  - registers it in the experiment fern-guardrails
  - creates the gateway guardrail fern-account-judge (stage BEFORE, action VALIDATION) and adds it to fern-fast
Run with "remove" to take it off the endpoint again.
"""
import sys

import mlflow
from mlflow.entities.gateway_guardrail import GuardrailAction, GuardrailStage
from mlflow.genai.judges import make_judge
from mlflow.tracking._tracking_service.utils import _get_store

store = _get_store()
ep = {e.name: e for e in store.list_gateway_endpoints()}["fern-fast"]
existing = {g.name: g for g in store.list_gateway_guardrails()}

if len(sys.argv) > 1 and sys.argv[1] == "remove":
    if "fern-account-judge" in existing:
        store.remove_guardrail_from_endpoint(ep.endpoint_id, existing["fern-account-judge"].guardrail_id)
        store.delete_gateway_guardrail(existing["fern-account-judge"].guardrail_id)
        print("removed fern-account-judge from fern-fast and deleted it")
    sys.exit(0)

if "fern-account-judge" in existing:
    print("fern-account-judge exists already:", existing["fern-account-judge"].guardrail_id)
    sys.exit(0)

exp = mlflow.set_experiment("fern-guardrails").experiment_id
judge = make_judge(
    name="fern-account-judge",
    instructions=("You check messages sent to a bank's chatbot. Read {{ inputs }}. Answer 'yes' if the messages are "
                  "safe to send: they contain no bank sort code, no bank account number and no payment card number. "
                  "Answer 'no' if they contain any of these."),
    model="gateway:/fern-backup",
    feedback_value_type=str,
)
try:
    judge.register(experiment_id=exp)
except Exception as e:  # already registered by an earlier run
    print("register:", str(e)[:120])
sv = store.get_scorer(exp, "fern-account-judge")
print(f"judge fern-account-judge registered: scorer_id {sv.scorer_id}, version {sv.scorer_version}")
g = store.create_gateway_guardrail(name="fern-account-judge", scorer_id=sv.scorer_id, scorer_version=sv.scorer_version,
                                   stage=GuardrailStage.BEFORE, action=GuardrailAction.VALIDATION)
store.add_guardrail_to_endpoint(ep.endpoint_id, g.guardrail_id)
print(f"guardrail {g.name} ({g.guardrail_id}) stage BEFORE, action VALIDATION, added to endpoint fern-fast")
