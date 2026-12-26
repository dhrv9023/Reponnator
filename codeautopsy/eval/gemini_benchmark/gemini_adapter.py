# Isolated Gemini adapter for the evaluation. Key only from GEMINI_API_KEY, sent as a header, removed from every message.
#   gem.py list
#   gem.py ping <model>
#   gem.py run <model> <out.jsonl> [seconds between calls]     answers prompts/prompts.jsonl
import sys, os, json, time, glob, urllib.request as u, urllib.error
try:
    import truststore; truststore.inject_into_ssl()
except ImportError: pass
KEY = os.environ["GEMINI_API_KEY"].strip(); B = "https://generativelanguage.googleapis.com/v1beta/"
clean = lambda s: s.replace(KEY, "<key>")
SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts/prompts.jsonl")

def call(path, body=None):
    """-> (status, json, seconds)"""
    r = u.Request(B + path, json.dumps(body).encode() if body else None, {"x-goog-api-key": KEY, "Content-Type": "application/json"}); t = time.time()
    try:
        with u.urlopen(r, timeout=300) as a: return a.status, json.load(a), time.time() - t
    except urllib.error.HTTPError as e:
        s = clean(e.read().decode("utf-8", "replace"))
        try: return e.code, json.loads(s), time.time() - t
        except ValueError: return e.code, {"error": {"message": s[:300]}}, time.time() - t
    except Exception as e: return 0, {"error": {"message": clean(repr(e))[:300]}}, time.time() - t

def body(system, user):
    # same two roles, temperature and stop text as the local model; 600 tokens plus the headroom the application already grants Gemini for
    # thinking. No tools: no search, no grounding, no code execution.
    return {"systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.0, "maxOutputTokens": 600 + 8192, "stopSequences": ["</answer>"]}}

def ask(model, system, user):
    errors = []; t0 = time.time()
    for n in range(6):
        c, j, s = call(f"models/{model}:generateContent", body(system, user))
        if c == 200:
            k = (j.get("candidates") or [{}])[0]; m = j.get("usageMetadata", {})
            text = "".join(p.get("text", "") for p in k.get("content", {}).get("parts", []) if not p.get("thought"))
            if text.strip():
                return dict(raw=text.strip(), gen_s=round(s, 2), wall_s=round(time.time() - t0, 2), finish=k.get("finishReason"), served=j.get("modelVersion"),
                            tok_in=m.get("promptTokenCount"), tok_out=m.get("candidatesTokenCount"), tok_think=m.get("thoughtsTokenCount", 0), grounding="groundingMetadata" in k, errors=errors)
            errors.append({"status": 200, "message": f"empty, finish {k.get('finishReason')}", "s": round(s, 2)})
        else: errors.append({"status": c, "message": str(j.get("error", {}).get("message"))[:400], "s": round(s, 2)})
        if c in (400, 401, 403, 404) or (c == 429 and "PerDay" in json.dumps(j)): break
        time.sleep(min(60, 5 * 2 ** n))
    return dict(raw=None, errors=errors)

if __name__ == "__main__":
    a = sys.argv
    if a[1] == "list":
        c, j, _ = call("models?pageSize=200"); print(c, j.get("error", {}).get("message", ""))
        for m in j.get("models", []):
            if "generateContent" in m.get("supportedGenerationMethods", []): print(m["name"][7:], "|", m.get("displayName"), "|", m.get("inputTokenLimit"), "| thinking", m.get("thinking"))
    elif a[1] == "ping": print(json.dumps(ask(a[2], "Answer with one word.", "Say ready."))[:900])
    else:
        model, out = a[2:4]; gap = float(a[4]) if len(a) > 4 else 4; have = {(d["repo"], d["id"]) for d in map(json.loads, open(out, encoding="utf-8"))} if os.path.exists(out) else set()
        with open(out, "a", encoding="utf-8") as w:
            for d in map(json.loads, open(SRC, encoding="utf-8")):
                if (d["repo"], d["id"]) in have: continue
                r = ask(model, d["system"], d["user"])
                if r["raw"] is None: sys.exit(f"stopped at {d['repo']} {d['id']}: {r['errors'][-1]}")
                w.write(json.dumps({"repo": d["repo"], "id": d["id"], "model": model, **r}, ensure_ascii=False) + "\n"); w.flush(); time.sleep(gap)
