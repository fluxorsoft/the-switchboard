"""Chapter 12: caching. The same question, no second bill, and when caching is wrong for a bank.

  make lab CH=12 GW=litellm   (an in-memory cache in the gateway, off unless a request asks for it)
  make lab CH=12 GW=apisix    (the ai-cache plugin with Redis, on the fern-fast-cached route)

MLflow's AI Gateway has no response cache (3.18.0), so there is no MLflow run. About 6 small calls.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "common"))
from fern import PROMPTS, chat, gateway, header, line, need_gateway, stamp  # noqa: E402

name = need_gateway(sys.argv, allowed=("litellm", "apisix"))
gw = gateway(name)
stamp()
if name == "litellm":
    opts = {"extra": {"cache": {"use-cache": True}}}
    status = lambda r: (f"cache key {'set' if r.headers.get('x-litellm-cache-key') else 'none'}, "  # noqa: E731
                        f"cost header {r.headers.get('x-litellm-response-cost')} ")
else:
    opts = {"headers": {"X-Fern-Cache": "on"}}
    status = lambda r: f"X-AI-Cache-Status {r.headers.get('X-AI-Cache-Status')} "  # noqa: E731

q = f"{PROMPTS['howto']} (asked at {time.strftime('%H:%M:%S')})"   # a new question each run, so the first is a miss
header("1. The same question twice, with the cache on for these requests")
a = chat(gw, q, **opts)
print(line("first ask", a, status(a)))
b = chat(gw, q, **opts)
print(line("second ask", b, status(b)))
print(f"  same words back: {a.text == b.text}; time {a.seconds:.2f}s then {b.seconds:.2f}s")
print("  (the token counts on a cached answer are the stored answer's; Google was not called and nothing was billed)")

header("2. The same words with the cache off: a new answer, a new bill")
c = chat(gw, q)
print(line("cache off", c, status(c)))
print(f"  same words as the cached answer: {c.text == a.text}")

header("3. Why caching can be wrong for a bank: two different customers, the same words")
q2 = f"Is my card blocked? I am customer {{n}}. (run {time.strftime('%H%M%S')})"
x = chat(gw, q2.replace("{n}", "A"), **opts, )
y = chat(gw, q2.replace("{n}", "A"), app="cards-assistant", **opts)
print(line("app ask-fern", x, status(x)))
print(line("app cards-assistant", y, status(y)))
print("  the second app got the first app's answer from the cache: the key is the request's words and model, "
      "not who asked. A bank caches only answers that are the same for everyone (opening hours, how-tos), "
      "never anything about one customer")
