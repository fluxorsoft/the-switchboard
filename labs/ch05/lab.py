"""Chapter 5 (and the examples Chapter 2 quotes): Ask Fern v0 calls Gemini directly, then what goes wrong.

No gateway: the app holds a Google credential itself and calls Vertex AI (gemini-3.5-flash-lite, global endpoint).
Parts:
  A  the first real v0 call: the request body and the response, in full
  B  tokens: two questions without a system prompt, then with Fern's system prompt
  C  a three-turn chat: the tokens in grow with every turn
  D  temperature: the same question three times at 0 and three times at 2 (the highest), on both models
  E  streaming: the chunks, the usage chunk and [DONE], with the time each arrived
  F  embeddings: how close three sentences are in meaning
  G  the problems a gateway fixes, each one measured
About 45 small calls and 3 embeddings: about one US cent.
"""
import json
import math
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
import requests  # noqa: E402
from fern import ENV, PROMPTS, SYSTEM_PROMPT, cost, gemini, google, google_token, header, line, stamp  # noqa: E402

P = ENV["GOOGLE_CLOUD_PROJECT"]
spent = 0.0


def run(label, r, extra=""):
    global spent
    print(line(label, r, extra))
    tin, tout = r.usage
    spent += cost(r.model, tin, tout)
    return r


stamp()
header("A. The first real Ask Fern v0 call: what the app sends, and what comes back")
url = (f"https://aiplatform.googleapis.com/v1/projects/{P}/locations/global/publishers/google/models/"
       "gemini-3.5-flash-lite:generateContent")
body = {"systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": PROMPTS["clean"]}]}],
        "generationConfig": {"maxOutputTokens": 200}}
print(f"POST {url}")
print("Authorization: Bearer ya29.... (a Google access token, about an hour long)")
print(json.dumps(body, indent=2))
raw = google("POST", url, body)
resp = dict(raw.body)
resp.pop("responseId", None)
print(f"\nHTTP {raw.status} in {raw.seconds:.2f}s:")
out = json.dumps(resp, indent=2)
for sig in re.findall(r'"thoughtSignature": "([^"]+)"', out):
    out = out.replace(sig, sig[:10] + "... (an opaque signature Gemini returns)")
print(out[:1800])
um = raw.body.get("usageMetadata", {})
spent += cost("gemini-3.5-flash-lite", um.get("promptTokenCount", 0), um.get("candidatesTokenCount", 0))

header("B. Tokens: Google's own count, in and out")
for k in ("clean", "howto"):
    r = run(f"{k}, no system prompt", gemini(PROMPTS[k], system=None))
    print(f"    usage: {r.usage[0]} tokens in, {r.usage[1]} tokens out")
with_sp = run("clean, Fern's system prompt", gemini(PROMPTS["clean"]))
without = gemini(PROMPTS["clean"], system=None).usage[0]
print(f"    Fern's system prompt ({len(SYSTEM_PROMPT)} characters) adds {with_sp.usage[0] - without} tokens "
      f"to every call ({with_sp.usage[0]} against {without})")

header("C. A three-turn chat: every turn sends the whole conversation again")
history = []
for turn, q in enumerate([PROMPTS["clean"], "And on Saturdays?", PROMPTS["howto"]], 1):
    history.append({"role": "user", "content": q})
    r = run(f"turn {turn}", gemini(history))
    history.append({"role": "assistant", "content": r.text})
    print(f"    turn {turn}: {r.usage[0]} tokens in ({len(history) - 1} earlier messages sent again)")

header("D. Temperature: 'How do I report a lost card?' three times at 0 and three times at 2")
for model in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite"):
    for t in (0, 2):
        answers = []
        for _ in range(3):
            r = gemini(PROMPTS["howto"], model=model, temperature=t, max_tokens=80)
            spent += cost(model, *r.usage)
            answers.append(r.text.strip().replace("\n", " "))
        print(f"  {model}, temperature {t}: {len(set(answers))} different answer(s) of 3")
        for a in answers:
            print(f"    - {a[:150]}")
print("  Google's model page says gemini-3.5-flash-lite ignores a custom temperature (it always uses 1.0);"
      " gemini-3.1-flash-lite accepts 0.0 to 2.0")

header("E. Streaming: the same Leeds question, chunk by chunk (Vertex AI's OpenAI-compatible endpoint)")
surl = f"https://aiplatform.googleapis.com/v1/projects/{P}/locations/global/endpoints/openapi/chat/completions"
t0 = time.perf_counter()
s = requests.post(surl, stream=True, timeout=60, headers={"Authorization": f"Bearer {google_token()}"}, json={
    "model": "google/gemini-3.5-flash-lite", "stream": True, "stream_options": {"include_usage": True},
    "max_tokens": 200, "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                                    {"role": "user", "content": PROMPTS["clean"]}]})
for raw_line in s.iter_lines():
    if raw_line:
        txt = raw_line.decode()
        if txt.startswith("data:"):
            data = txt[5:].strip()
            shown = data
            if data != "[DONE]":
                obj = json.loads(data)
                obj.pop("id", None)
                shown = json.dumps(obj)
                for sig in re.findall(r'"thought_signature": "([^"]+)"', shown):
                    shown = shown.replace(sig, sig[:10] + "...")
                if obj.get("usage"):
                    spent += cost("gemini-3.5-flash-lite", obj["usage"]["prompt_tokens"],
                                  obj["usage"]["completion_tokens"])
            print(f"  +{time.perf_counter() - t0:5.2f}s  data: {shown[:600]}")

header("F. Embeddings: three sentences as 3,072 numbers each (gemini-embedding-001, europe-west2)")
eurl = (f"https://europe-west2-aiplatform.googleapis.com/v1/projects/{P}/locations/europe-west2/publishers/google/"
        "models/gemini-embedding-001:predict")
texts = ["I lost my card", "My card is missing", "When does the Leeds branch open?"]
vecs = []
for t in texts:
    e = google("POST", eurl, {"instances": [{"content": t}]})
    v = e.body["predictions"][0]["embeddings"]
    vecs.append(v["values"])
    spent += v["statistics"]["token_count"] * 0.15 / 1e6
    print(f"  {t!r}: {len(v['values'])} numbers, {v['statistics']['token_count']} tokens, first three "
          f"{[round(x, 4) for x in v['values'][:3]]}")


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / math.sqrt(sum(x * x for x in a) * sum(y * y for y in b))


for i, j in ((0, 1), (0, 2), (1, 2)):
    print(f"  similarity {texts[i]!r} and {texts[j]!r}: {cos(vecs[i], vecs[j]):.3f}")

header("G. What goes wrong without a gateway, each problem measured")
r2 = google("GET", f"https://serviceusage.googleapis.com/v1/projects/{P}/services?filter=state:ENABLED&pageSize=200")
n = len(r2.body.get("services", [])) if r2.ok else 0
print(f"  1. the credential: the token Ask Fern uses for Gemini also lists the project's {n} enabled APIs "
      f"(HTTP {r2.status}); scope cloud-platform means whatever the account may do, the chatbot may do")
times, total = [], 0.0
for k in range(5):
    r = run(f"  2. spend, call {k + 1}", gemini(PROMPTS["howto"]))
    total += cost(r.model, *r.usage)
    times.append(r.seconds)
per = total / 5
print(f"     ${per:.7f} a call; at 20,000 questions a day: about ${per * 20000 * 30:,.2f} a month, with no budget, "
      "no alert and no per-team bill")
print(f"  3. waiting: fastest {min(times):.2f}s, median {statistics.median(times):.2f}s, slowest {max(times):.2f}s")
run("  4. model down (us-central1)", gemini(PROMPTS["clean"], location="us-central1"))
print("     Gemini 3.5 Flash-Lite is not served in us-central1: the customer gets an error, there is no plan B")
r = run("  5. account data", gemini(PROMPTS["account"]))
print(f"     the fake sort code and account number left the laptop in a {r.usage[0]}-token prompt; nothing checked it")
print("  6. records: v0 keeps none. 0 log rows, 0 per-team costs, no key per app; the only bill is the project's"
      " total, a day or more later")
print(f"\nmeasured cost of this lab: ${spent:.5f} at list prices")
