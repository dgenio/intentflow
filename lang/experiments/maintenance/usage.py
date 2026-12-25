"""What a run cost, from the agent's own transcript.

`output`  tokens the agent wrote (reasoning included)
`grown`   tokens its context grew by after the first request: everything it read and wrote for the task
`turns`, `tools`, `sec`  requests, tool calls, seconds from first request to last
"""
import datetime, json
from pathlib import Path


def usage(path):
    seen, order, tools, texts, stamps = {}, [], {}, [], []
    for line in Path(path).read_text().splitlines():
        try: e = json.loads(line)
        except ValueError: continue
        m = e.get("message") or {}
        if e.get("type") == "assistant":
            if m.get("id") not in seen: order.append(m.get("id"))
            seen[m.get("id")] = m.get("usage") or {}
            stamps.append(e["timestamp"])
            for c in m.get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_use": tools[c["id"]] = (c["name"], json.dumps(c["input"]))
                if isinstance(c, dict) and c.get("type") == "text": texts.append(c["text"])
    size = lambda u: sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    when = [datetime.datetime.fromisoformat(s) for s in stamps]
    done = [n for n, _ in tools.values()]
    return {"turns": len(order), "tools": sum(n != "SubagentHandback" for n in done), "output": sum(u.get("output_tokens") or 0 for u in seen.values()),
            "grown": size(seen[order[-1]]) - size(seen[order[0]]) if order else 0, "sec": round((when[-1] - when[0]).total_seconds()) if when else 0,
            "finished": "SubagentHandback" in done, "calls": list(tools.values()), "final": texts[-1] if texts else ""}
