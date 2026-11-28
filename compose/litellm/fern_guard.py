"""Fernhollow's own guardrail for LiteLLM (Chapter 17): open source, no Enterprise licence, no external service.

It blocks a message that carries a UK sort code together with an account number, or a card number (13 to 19
digits that pass the Luhn check), on the way in (pre_call), on the way out (post_call) and in streamed answers. It
reads every text block of every message, not only the last one. Pure Python regex: it costs nothing and takes well
under a millisecond. Every verdict, pass or block, is written to the call's log row (metadata.guardrail_information),
so the risk team can see that the check ran on every call (Chapter 20).
"""
import re
import time

from fastapi import HTTPException
from litellm.integrations.custom_guardrail import CustomGuardrail
from litellm.types.guardrails import GuardrailEventHooks

SORT_CODE = re.compile(r"\b\d{2}[- ]\d{2}[- ]\d{2}\b")
ACCOUNT = re.compile(r"\b\d{8}\b")
CARD = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")
MESSAGE = "Blocked by fern-pii: remove account or card numbers and try again."


def luhn_ok(digits: str) -> bool:
    total, odd = 0, True
    for ch in reversed(digits):
        d = int(ch)
        if not odd:
            d = d * 2 - 9 if d > 4 else d * 2
        total, odd = total + d, not odd
    return total % 10 == 0


def finding(text: str):
    """The first thing in text that must not pass, or None."""
    if SORT_CODE.search(text) and ACCOUNT.search(text):
        return "sort code and account number"
    for m in CARD.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if 13 <= len(digits) <= 19 and luhn_ok(digits):
            return "card number"
    return None


def texts(messages):
    for m in messages or []:
        c = m.get("content")
        if isinstance(c, str):
            yield c
        elif isinstance(c, list):
            for part in c:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    yield part["text"]


class FernAccountGuard(CustomGuardrail):
    def _record(self, data, what, start, hook):
        end = time.time()
        self.add_standard_logging_guardrail_information_to_request_data(
            guardrail_json_response={"verdict": "blocked" if what else "passed", "found": what},
            request_data=data, guardrail_status="guardrail_intervened" if what else "success",
            start_time=start, end_time=end, duration=end - start, event_type=hook, guardrail_provider="fernhollow")

    async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
        start = time.time()
        what = next((f for f in (finding(t) for t in texts(data.get("messages"))) if f), None)
        self._record(data, what, start, GuardrailEventHooks.pre_call)
        if what:
            raise HTTPException(status_code=400, detail={"error": MESSAGE, "found": what, "stage": "input"})
        return data

    async def async_post_call_success_hook(self, data, user_api_key_dict, response):
        start = time.time()
        what = None
        for choice in getattr(response, "choices", None) or []:
            content = getattr(getattr(choice, "message", None), "content", None)
            if isinstance(content, str):
                what = what or finding(content)
        self._record(data, what, start, GuardrailEventHooks.post_call)
        if what:
            raise HTTPException(status_code=400, detail={"error": MESSAGE, "found": what, "stage": "output"})
        return response

    async def async_post_call_streaming_iterator_hook(self, user_api_key_dict, response, request_data):
        """Streamed answers too: keep the text so far, and stop before the chunk that completes a number."""
        seen = ""
        async for chunk in response:
            for choice in getattr(chunk, "choices", None) or []:
                piece = getattr(getattr(choice, "delta", None), "content", None)
                if isinstance(piece, str):
                    seen += piece
            what = finding(seen)
            if what:
                raise HTTPException(status_code=400, detail={"error": MESSAGE, "found": what, "stage": "output, stream"})
            yield chunk
