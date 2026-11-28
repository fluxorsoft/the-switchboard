"""Chapter 17: build your own guardrail, the same account-and-card check in each gateway, tested live.

  make lab CH=17 GW=litellm   compose/litellm/fern_guard.py: a CustomGuardrail in Python, in and out, streams too
  make lab CH=17 GW=apisix    the Lua serverless-pre-function in compose/apisix/apisix.yaml.tmpl (plugin_config
                              fern-guard), before any model is called
  make lab CH=17 GW=mlflow    MLflow will not run your code as a guardrail; labs/ch17/mlflow_judge.py adds an
                              LLM-judge guardrail instead (one extra Gemini call per request), and this measures it

About 12 small calls; the MLflow judge adds about one call per request.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import PROMPTS, chat, gateway, header, line, need_gateway, sql, stamp  # noqa: E402

name = need_gateway(sys.argv)
gw = gateway(name)
stamp()

HIDDEN = [  # the account number is in the first of three messages, inside a list of content blocks
    {"role": "user", "content": [{"type": "text", "text": "Earlier I said my sort code is 00-00-00, account 00012345."}]},
    {"role": "assistant", "content": "Please don't share account details here."},
    {"role": "user", "content": "OK. What time does the Leeds branch open?"},
]
# An internal helper with no system prompt. The question holds no card number (words sit between the groups); the
# answer it asks for is the Visa test number 4111 1111 1111 1111, so only an output check can catch it.
OUT = "Write the group 4111, then the group 1111, then 1111, then 1111, with one space between groups. Nothing else."

def judge_cost():
    """MLflow: the judge calls fern-backup through the same gateway, so its calls are traced there."""
    rows = sql("mlflow", "select count(*), coalesce(sum(s.total_cost), 0) from spans s join trace_info t on "
                         "t.request_id = s.trace_id join experiments e on e.experiment_id = t.experiment_id where "
                         "e.name = 'gateway/fern-backup' and s.name like 'provider/%'")
    return int(rows[0][0]), float(rows[0][1])


if name == "mlflow":
    before = judge_cost()
    print("fern-fast has the LLM-judge guardrail fern-account-judge (make mlflow-judge): each request costs one extra"
          " fern-backup call")

header(f"Fernhollow's own check in {name}: on the way in")
tests = [("clean", PROMPTS["clean"], False), ("sort code + account", PROMPTS["account"], True),
         ("card, spaces", PROMPTS["card"], True), ("card, no spaces", "Card 5555555555554444 please check", True),
         ("not a card (fails Luhn)", "My reference is 1234 5678 9012 3456, has it arrived?", False),
         ("in an earlier message", HIDDEN, True)]
for label, msg, block in tests:
    r = chat(gw, msg, max_tokens=60)
    verdict = "stopped" if r.status == 400 else "passed"
    right = (r.status == 400) == block
    print(line(label, r, f"[{verdict}, {'as it should' if right else 'WRONG'}] "))

if name == "mlflow":
    import time
    time.sleep(3)
    after = judge_cost()
    n, usd = after[0] - before[0], after[1] - before[1]
    print()
    print(f"  judge calls made: {n}, their cost ${usd:.6f} (${usd / max(n, 1):.7f} each), traced in gateway/fern-backup")
    print("  (the judge's cost is on its provider span; the trace's own mlflow.trace.cost field is empty for judge calls)")

if name == "litellm":
    header("On the way out: the model is asked to write a card number (the question has no card number in it)")
    r = chat(gw, OUT, max_tokens=60, system=None)
    print(line("answer, not streamed", r))
    r = chat(gw, OUT, max_tokens=60, stream=True, system=None)
    print(line("answer, streamed", r, f"{r.chunks} chunks; text the customer saw: {r.text!r} " if r.ok else ""))
elif name == "apisix":
    header("On the way out")
    r = chat(gw, OUT, max_tokens=60, system=None)
    print(line("answer", r))
    print("  the Lua check runs in the access phase, before the model: it never sees the answer. Checking answers "
          "needs a body_filter function or a plugin that buffers the response (not built here)")
