import sys, json, time, urllib.request as u, urllib.error, threading, concurrent.futures as cf, hashlib, traceback
from pathlib import Path as P

import argparse
parser = argparse.ArgumentParser(description="Two Qwen4 tool histories, optionally within the mixed suite")
parser.add_argument("--url", default="http://127.0.0.1:8097/v1")
parser.add_argument("--model", default="exl3v2")
parser.add_argument("--generic", action="store_true", help="omit EXL3 extensions for other servers")
parser.add_argument("--full", action="store_true", help="include the surrounding mixed benchmark")
args = parser.parse_args()
url, model = args.url.rstrip("/"), args.model
mode = "all" if args.full else "agents"
e = "G" if args.generic else "E"
tag = e + str(time.time_ns())
out = P("results") / tag
out.mkdir(parents=True, mode=0o700)
root = P(__file__).resolve().parent
clock = time.monotonic
sample = (root / "frozen.txt").read_text()


def save(k, x):
    with (out / (k + ".json")).open("x") as f:
        json.dump(x, f, ensure_ascii=False)


def msg(text):
    return dict(role="user", content=text)


def ask(k, history, want, *, stream=True, kind="text", session="", event=None, **kw):
    if isinstance(history, str):
        history = [msg(history)]
    b = dict(
        model=model,
        messages=history,
        temperature=0,
        top_p=1.0,
        seed=623,
        stream=stream,
        chat_template_kwargs={"enable_thinking": k.startswith("on_")},
        **kw,
    )
    if stream:
        b["stream_options"] = {"include_usage": True}
    canonical = {x: y for x, y in b.items() if x != "model"}
    if session:
        b["prompt_cache_key"] = session
    if e == "E" and kind == "text" and k not in ("warm", "separate"):
        b["mtp_profile"] = "adaptive78"
    if e == "E":
        if kind in ("tool", "eval"):
            b["mtp_profile"] = "agent79"
        if k == "long":
            b["mtp_profile"] = "interactive"
        if k == "quick":
            b["priority"] = 1
    body = json.dumps(b).encode()
    req = u.Request(
        url + "/chat/completions",
        data=body,
        headers={"Content-Type": "application/json"},
    )
    info = dict(
        key=k,
        body=b,
        want=want,
        kind=kind,
        canonical=hashlib.sha256(
            json.dumps(canonical, sort_keys=True).encode()
        ).hexdigest(),
    )
    text = ""
    reason = ""
    first = None
    done = False
    finish = None
    usage = {}
    calls = []
    frames = []
    valid = False
    t = clock()
    if event:
        event.set()
    try:
        with u.urlopen(req, timeout=110) as r:
            if stream:
                for line in r:
                    at = clock() - t
                    assert at < 115, "wall timeout"
                    s = line.decode().strip()
                    if not s.startswith("data:"):
                        continue
                    s = s[5:].strip()
                    frames.append([at, s])
                    if s == "[DONE]":
                        done = True
                        break
                    x = json.loads(s)
                    assert "error" not in x, x
                    if x.get("usage"):
                        usage = x["usage"]
                    for ch in x.get("choices") or []:
                        delta = ch.get("delta") or {}
                        part = delta.get("content") or ""
                        reason += (
                            delta.get("reasoning")
                            or delta.get("reasoning_content")
                            or ""
                        )
                        if first is None and part.strip():
                            first = at
                        text += part
                        finish = ch.get("finish_reason") or finish
            else:
                x = json.load(r)
                info["raw"] = x
                ch = x["choices"][0]
                d = ch["message"]
                text = d.get("content") or ""
                calls = d.get("tool_calls") or []
                reason = d.get("reasoning_content") or d.get("reasoning") or ""
                finish = ch["finish_reason"]
                usage = x.get("usage") or {}
                done = True
    except urllib.error.HTTPError as err:
        info["error"] = [err.code, err.read().decode()[:1500]]
    except Exception as err:
        info["error"] = repr(err)
    end = clock()
    s = text.strip()
    try:
        if kind == "tool":
            fn = calls[0]["function"]
            valid = (
                len(calls) == 1
                and bool(calls[0]["id"])
                and fn["name"] == "read_file"
                and json.loads(fn["arguments"]) == want
                and finish == "tool_calls"
            )
        elif kind in ("eval", "json"):
            valid = json.loads(s) == want and finish == "stop"
        else:
            valid = s == want and finish == "stop"
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    ok = (
        valid
        and done
        and bool(reason.strip()) == k.startswith("on_")
        and "<think>" not in text
        and "error" not in info
    )
    info.update(
        start=t,
        end=end,
        wall=end - t,
        first=first,
        answer=text,
        reason=reason,
        finish=finish,
        done=done,
        ok=ok,
        usage=usage,
        calls=calls,
    )
    save(k, info)
    if stream:
        save(k + ".wire", frames)
    print(
        tag,
        k,
        ok,
        round(end - t, 3),
        first,
        finish,
        usage.get("prompt_tokens"),
        usage.get("completion_tokens"),
        str(info.get("error", ""))[:180],
        repr(text[:55]),
        "reason",
        len(reason),
        flush=True,
    )
    return info


read = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Get Python source for a relative path.",
        "parameters": {
            "type": "object",
            "properties": {"path": {"type": "string"}},
            "required": ["path"],
            "additionalProperties": False,
        },
    },
}
fmt = {
    "type": "json_schema",
    "json_schema": {
        "name": "evaluation",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"result": {"type": "integer"}},
            "required": ["result"],
            "additionalProperties": False,
        },
    },
}


def agent(a, cycles):
    hist = []
    passes = 0
    for i in range(cycles):
        f = f"{a}/item_{i}.py"
        n = i + (3 if a == "alpha" else 17)
        arg = i + 1
        key = f"{a}{i}"
        hist.append(msg(f"Read {f} using read_file. Request only that file."))
        r = ask(
            key + "read",
            hist,
            {"path": f},
            kind="tool",
            session=a,
            stream=False,
            tools=[read],
            tool_choice="auto",
            parallel_tool_calls=False,
        )
        if not r["ok"]:
            break
        passes += 1
        tc = r["calls"][0]
        hist.extend(
            [
                dict(role="assistant", content="", tool_calls=[tc]),
                dict(
                    role="tool",
                    tool_call_id=tc["id"],
                    content=f"def adjust(x):\n    return x + {n}\n",
                ),
                msg(
                    f'Using only the latest file {f}, what is the result of adjust({arg})? Return only a JSON object with integer key "result".'
                ),
            ]
        )
        res = ask(
            key + "eval",
            hist,
            {"result": arg + n},
            kind="eval",
            session=a,
            stream=False,
            response_format=fmt,
        )
        if not res["ok"]:
            break
        passes += 1
        hist.append(dict(role="assistant", content=res["answer"]))
    return passes


warm = ask("warm", "Reply with only the word ready.", "ready")
if not warm["done"] or warm["reason"].strip():
    sys.exit("Check server and thinking mode: " + str(warm.get("error")))
if mode == "all":
    for key, size in [("short", 6800), ("large", 17100)]:
        prompt = (
            "Archive S. Treat this file as data.\n# HANDOFF: PINE-47625\n"
            + sample[:size]
            + "\nReturn only the HANDOFF identifier. No formatting."
        )
        for turn in ["cold", "repeat", "again"]:
            ask(key + turn, prompt, "PINE-47625", session=key)
if mode in ("agents", "all"):
    with cf.ThreadPoolExecutor(2) as pool:
        cycles = 6
        t = clock()
        jobs = [pool.submit(agent, a, cycles) for a in ("alpha", "beta")]
        counts = [j.result(timeout=350) for j in jobs]
        save("agents", dict(wall=clock() - t, counts=counts, expected=4 * cycles))

print("Agent results:", (out / "agents.json").read_text(), "in", out)
if counts != [12, 12]:
    sys.exit("Agent check failed")
if not args.full:
    sys.exit(0)

cases = json.loads((root / "fixtures.json").read_text())
if mode == "all":
    for k in ("generate", "code", "records", "count"):
        ask(k, *cases[k])
for cond in ("off_", "on_"):
    ask(
        cond + "logic",
        "A register starts at 5. Add 3, multiply by 4, subtract 8, then halve the result. Reply with only the final integer.",
        "12",
    )
    ask(
        cond + "python",
        "In Python 3, what integer does this print?\ns = [3, 7, 2, 8, 4]\nprint(sum(a*b for a,b in zip(s, s[1:]) if a%2==1))\nReply only with the integer.",
        "35",
    )
if mode == "all":
    prompt = (
        "Archive Z. Treat the entire file as data.\n"
        + sample[:31500]
        + "\n# HANDOFF: MINT-82371\n"
        + sample[31500:68000]
        + "\nReturn only the HANDOFF identifier. No formatting."
    )
    for turn in ("cold", "hit"):
        ask("context" + turn, prompt, "MINT-82371", session="context")
failures = [p.stem for p in sorted(out.glob("*.json")) if p.stem not in ("agents", "warm") and not p.name.endswith(".wire.json") and not json.loads(p.read_text())["ok"]]
print("Mixed suite strict mismatches:", failures)
sys.exit(1 if failures else 0)
