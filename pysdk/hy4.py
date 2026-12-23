"""Direct CodeBuddy Hy4 transport for the simulation. No local service required."""
import gzip
import json
import os
import time
import uuid
from pathlib import Path

import requests

BASE_URL = "https://copilot.tencent.com/v2"
MODEL = "hy4std"


def load_headers(path):
    # The origin is fixed. Only static headers come from the rotating secret.
    try:
        fields = json.loads(path.read_bytes())["headers"]
        headers = {}
        for field in fields:
            name = field["name"].lower()
            if name.startswith("x-") or name in (
                "authorization", "user-agent", "accept", "accept-language", "sec-fetch-mode"
            ):
                value = field["value"]
                if not isinstance(value, str) or "\r" in value or "\n" in value:
                    raise ValueError
                headers[name] = value
        auth = headers["authorization"].split()
        if len(auth) != 2 or auth[0].lower() != "bearer":
            raise ValueError
    except (OSError, ValueError, AttributeError, TypeError, KeyError):
        raise ValueError(f"Check HY4_CREDS ({path}): expected CodeBuddy headers with bearer authorization") from None
    return headers


def read_stream(lines, deadline=None):
    answer, reasoning = [], []
    size = 0
    for line in lines:
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError("Hy4: completion deadline exceeded")
        if not line.startswith(b"data:"):
            continue
        data = line[5:].strip()
        if not data:
            continue
        if data == b"[DONE]":
            text = "".join(answer)
            if not text.strip():
                raise ValueError("Hy4: empty completion")
            return text, "".join(reasoning)
        event = json.loads(data)
        if event.get("error") or (event.get("msg") and event.get("code") not in (None, "0", 0)):
            raise RuntimeError("Hy4: upstream stream error")
        if not event.get("choices"):
            continue
        choice = event["choices"][0]
        if choice.get("finish_reason") not in (None, "", "stop"):
            raise ValueError("Hy4: incomplete or filtered answer")
        delta = choice.get("delta") or {}
        for parts, key in ((answer, "content"), (reasoning, "reasoning_content")):
            part = delta.get(key)
            if part:
                if not isinstance(part, str):
                    raise ValueError("Hy4: malformed delta")
                size += len(part)
                if size > 1 << 20:
                    raise ValueError("Hy4: oversized completion")
                parts.append(part)
    raise ValueError("Hy4: stream ended before [DONE]")


class Hy4:
    def __init__(self):
        self.path = Path(os.getenv("HY4_CREDS") or os.getenv("CB_CREDS") or "~/proxy/creds.json").expanduser()
        load_headers(self.path)  # fail at startup, then re-read on every request
        self.compact_after = int(os.getenv("LLM_COMPACT_AFTER") or 32)
        if not 2 <= self.compact_after <= 256:
            raise ValueError("LLM_COMPACT_AFTER must be an integer from 2 to 256")

    def complete(self, system, user, temperature, max_tokens, timeout):
        if type(max_tokens) is not int or max_tokens < 1:
            raise ValueError("max_tokens must be a positive integer")
        payload = {"model": MODEL, "stream": True, "reasoning_effort": "high",
                   "temperature": temperature, "max_completion_tokens": min(max_tokens, 64000),
                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        body = gzip.compress(json.dumps(payload, ensure_ascii=False).encode())
        deadline = time.monotonic() + timeout
        for attempt in range(4):
            delay = 2 ** attempt if attempt else 0
            if time.monotonic() + delay >= deadline:
                raise TimeoutError("Hy4: completion deadline exceeded")
            if delay:
                time.sleep(delay)
            headers = load_headers(self.path)
            rid, now = uuid.uuid4().hex, str(int(time.time() * 1000))
            headers.update({
                "content-type": "application/json;charset=UTF-8", "content-encoding": "gzip",
                "accept-encoding": "identity", "x-model-id": MODEL,
                "x-request-id": rid, "x-conversation-request-id": rid,
                "x-conversation-message-id": uuid.uuid4().hex, "x-request-trace-id": str(uuid.uuid4()),
                "monitor_httpsendtime": now, "monitor_promptpreparestarttime": now,
            })
            try:
                with requests.post(BASE_URL + "/chat/completions", data=body, headers=headers,
                                   timeout=max(0.01, deadline - time.monotonic()), stream=True, allow_redirects=False) as response:
                    status = response.status_code
                    if status == 200:
                        return read_stream(response.iter_lines(), deadline)
                    if status != 429 and status < 500:
                        raise RuntimeError(f"Hy4 HTTP {status}")
                    error = f"Hy4 HTTP {status}"
            except requests.RequestException as exc:
                error = f"Hy4 transport failure ({type(exc).__name__})"
        raise RuntimeError(error)
