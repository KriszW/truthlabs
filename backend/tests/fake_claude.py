"""A stand-in for the Claude API that speaks its HTTP format, so tests use the real SDK.

Run it on its own to try the app without an API key:

    uvicorn tests.fake_claude:app --port 8100
    ANTHROPIC_BASE_URL=http://localhost:8100 ANTHROPIC_API_KEY=fake uvicorn truthlabs.main:app

It treats every sentence as a claim. The verdict depends on keywords, not on facts.
"""

import json
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse


def message(content: list[dict], stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_fake",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-6",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }


def json_message(data: dict, stop_reason: str = "end_turn") -> dict:
    return message([{"type": "text", "text": json.dumps(data)}], stop_reason)


def citation(url: str, title: str, quote: str) -> dict:
    return {
        "type": "web_search_result_location",
        "url": url,
        "title": title,
        "cited_text": quote,
        "encrypted_index": "x",
    }


def cited(text: str, *citations: dict) -> dict:
    return {"type": "text", "text": text, "citations": list(citations)}


def tag(name: str, body: dict) -> str:
    prompt = body["messages"][0]["content"]
    return re.search(rf"<{name}>\n(.*?)\n</{name}>", prompt, re.S)[1]


def note(source: int, claim_is: str) -> dict:
    return {"id": source, "says": "Something", "claim_is": claim_is}


def default_plan(body: dict) -> dict:
    return json_message(
        {"settles": "A date", "supporting": ["for it"], "contradicting": ["against it"]}
    )


def default_review(body: dict) -> dict:
    # Agrees with the verdict of `default_judge`.
    verdict = json.loads(default_judge(body)["content"][0]["text"])["verdict"]
    answer = {"supported": "true", "refuted": "false", "mixed": "partly"}[verdict]
    return json_message({"finding": "As the sources say.", "claim_is": answer, "question": ""})


def default_extract(body: dict) -> dict:
    sentences = re.findall(r"[^.!?\s][^.!?]*[.!?]", tag("text", body))
    claims = [{"text": s, "quote": s} for s in sentences]
    return json_message({"claims": claims, "omitted_claims": 0})


def default_research(body: dict) -> dict:
    claim = tag("claim", body)
    return message(
        [
            cited("One source addresses it.", citation("https://example.org/a", "Source A", claim)),
            cited(
                " Another gives background.",
                citation("https://example.com/b", "Source B", "Background on the topic."),
            ),
        ]
    )


def default_judge(body: dict) -> dict:
    claim = tag("claim", body)
    verdict, claim_is = "supported", "true"
    if "moon" in claim.lower():
        verdict, claim_is = "refuted", "false"
    elif "coffee" in claim.lower():
        verdict, claim_is = "mixed", "false"
    elif "secret" in claim.lower():
        verdict, claim_is = "unverified", "unclear"
    return json_message(
        {
            "verdict": verdict,
            "explanation": "The best available source addresses this directly [1].",
            "sources": [note(1, claim_is), note(2, "unclear")],
        }
    )


def _events(reply: dict):
    def event(name: str, **data):
        return f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n"

    yield event("message_start", message={**reply, "content": [], "stop_reason": None})
    for index, block in enumerate(reply["content"]):
        if block["type"] == "text":
            start = {"type": "text", "text": "", "citations": []}
            yield event("content_block_start", index=index, content_block=start)
            for item in block.get("citations", []):
                delta = {"type": "citations_delta", "citation": item}
                yield event("content_block_delta", index=index, delta=delta)
            delta = {"type": "text_delta", "text": block["text"]}
            yield event("content_block_delta", index=index, delta=delta)
        else:
            yield event("content_block_start", index=index, content_block=block)
        yield event("content_block_stop", index=index)
    delta = {"stop_reason": reply["stop_reason"], "stop_sequence": None}
    yield event("message_delta", delta=delta, usage={"output_tokens": 1})
    yield event("message_stop")


class FakeClaude:
    """Replace `extract`, `research`, `judge`, `plan` or `review` to script a reply.

    Each takes the request body. It returns a message, or an int to fail with that HTTP status.
    """

    def __init__(self):
        self.extract = default_extract
        self.research = default_research
        self.judge = default_judge
        self.plan = default_plan
        self.review = default_review
        self.requests: list[dict] = []
        self.app = FastAPI()
        self.app.post("/v1/messages")(self._messages)

    async def _messages(self, request: Request):
        body = await request.json()
        self.requests.append(body)
        if body.get("tools"):
            reply = self.research(body)
        elif body["system"].startswith("You pick out"):
            reply = self.extract(body)
        elif body["system"].startswith("You plan"):
            reply = self.plan(body)
        elif body["system"].startswith("Someone checked"):
            reply = self.review(body)
        else:
            reply = self.judge(body)
        if isinstance(reply, int):
            error = {"type": "error", "error": {"type": "api_error", "message": "scripted"}}
            return JSONResponse(error, reply)
        if body.get("stream"):
            return StreamingResponse(_events(reply), media_type="text/event-stream")
        return JSONResponse(reply)


app = FakeClaude().app
