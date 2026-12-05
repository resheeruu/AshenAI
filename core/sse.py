"""Pure parsers for streamed (Server-Sent Events) replies. No network, so they are unit-tested.

Each parser returns a list of events:
  ("delta", text)            a piece of the answer
  ("usage", (in, out))       token counts, only if the provider reports them
  ("done", None)             stream finished
  ("error", message)         provider reported an error inside the stream
"""
import json


def _load(line: str):
    line = line.strip()
    if not line.startswith("data:"):
        return None, line
    data = line[5:].strip()
    if data == "[DONE]":
        return None, "[DONE]"
    try:
        obj = json.loads(data)
    except json.JSONDecodeError:
        return None, ""
    return (obj if isinstance(obj, dict) else None), ""


def parse_openai_line(line: str) -> list:
    obj, marker = _load(line)
    if marker == "[DONE]":
        return [("done", None)]
    if obj is None:
        return []
    if "error" in obj:
        return [("error", "provider error")]
    events = []
    for choice in obj.get("choices") or []:
        text = (choice.get("delta") or {}).get("content")
        if text:
            events.append(("delta", text))
    usage = obj.get("usage")
    if usage:
        events.append(("usage", (usage.get("prompt_tokens"), usage.get("completion_tokens"))))
    return events


class AnthropicParser:
    """Anthropic's native stream spreads usage over several events, so this keeps a little state."""

    def __init__(self):
        self.inp = None
        self.out = None

    def feed(self, line: str) -> list:
        obj, _ = _load(line)
        if obj is None:
            return []
        kind = obj.get("type")
        if kind == "message_start":
            self.inp = ((obj.get("message") or {}).get("usage") or {}).get("input_tokens")
        elif kind == "content_block_delta":
            delta = obj.get("delta") or {}
            if delta.get("type") == "text_delta" and delta.get("text"):
                return [("delta", delta["text"])]
        elif kind == "message_delta":
            self.out = (obj.get("usage") or {}).get("output_tokens")
        elif kind == "message_stop":
            events = []
            if self.inp is not None or self.out is not None:
                events.append(("usage", (self.inp, self.out)))
            events.append(("done", None))
            return events
        elif kind == "error":
            return [("error", "provider error")]
        return []
