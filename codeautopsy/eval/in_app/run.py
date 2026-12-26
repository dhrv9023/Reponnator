"""
eval/in_app/run.py — the fresh question set, asked through the application itself: POST /api/qa, retrieval, prompt, model client, guard.

    python -m eval.in_app.run ollama                        phi4-mini, or OLLAMA_MODEL
    python -m eval.in_app.run gemini --i-agree-to-send      sends the questions and code of eval/in_app/repo (invented, not private) to Google

From codeautopsy/.  The key comes from GEMINI_API_KEY in .env and is never written.  A temporary data folder is used and removed.  Writes
results/<model>.jsonl: the text of the model and the final answer apart, times, tokens, requests that failed, sources, and a hash of each prompt.
The answers have to be graded by a person against questions.json; the summary counts only what a program can count.
"""

import argparse
import hashlib
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).parent
KEY = "example__parcel-desk"


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("provider", choices=["ollama", "gemini"])
    a.add_argument("--i-agree-to-send", action="store_true")
    args = a.parse_args()
    from dotenv import load_dotenv
    load_dotenv(HERE.parents[1] / ".env")
    if args.provider == "gemini" and not (args.i_agree_to_send and os.getenv("GEMINI_API_KEY")):
        sys.exit("Needs GEMINI_API_KEY in codeautopsy/.env and --i-agree-to-send. Nothing was sent.")
    tmp = tempfile.mkdtemp(prefix="codeautopsy-inapp-")
    os.environ.update(CODEAUTOPSY_DATA_ROOT=tmp, CACHE_DIR=os.path.join(tmp, "cache"), LLM_PROVIDER=args.provider, ALLOWED_HOSTS="testserver")
    try:
        _run(args.provider)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _run(provider: str) -> None:
    from fastapi.testclient import TestClient

    import config
    from chunking.chunk_orchestrator import chunk_and_embed_repository
    from parsing.parse_orchestrator import parse_repository
    from tests.repo_fixtures import build_repo
    from utils.tls import use_system_trust_store
    use_system_trust_store()
    root = HERE / "repo"
    files = {f.relative_to(root).as_posix(): f.read_text(encoding="utf-8") for f in sorted(root.rglob("*")) if f.is_file() and "__pycache__" not in f.parts}
    folder = build_repo(config.DATA_DIR, files, *KEY.split("__"))
    parse_repository(folder, force_reparse=True)
    chunk_and_embed_repository(folder, force_rechunk=True)

    from api.main import app
    from rag import faithfulness_guard, llm_client
    from rag.provider import configured
    seen: dict = {}
    generate, verify = llm_client.LLMClient.generate, faithfulness_guard.FaithfulnessGuard.verify

    def watched_generate(self, system, user, *rest, **kw):
        t0 = time.monotonic()
        try:
            text = generate(self, system, user, *rest, **kw)
        finally:
            seen.update(prompt=hashlib.sha256(f"{system}\0{user}".encode()).hexdigest()[:16], model_seconds=round(time.monotonic() - t0, 2), tokens=self.last_usage, call=self.last_call, asked=user)
        seen["raw"] = text
        return text

    def watched_verify(self, *rest, **kw):
        report = verify(self, *rest, **kw)
        seen.update(guard_changed=report.was_rewritten, refused=report.final_answer == faithfulness_guard.ABSTENTION_ANSWER)
        return report

    llm_client.LLMClient.generate, faithfulness_guard.FaithfulnessGuard.verify = watched_generate, watched_verify
    chosen, rows = configured(), []
    with TestClient(app) as client:
        client.post("/api/qa", json={"repo_key": KEY, "question": "What does base_price do?", "cloud_consent": chosen.id})      # loads the models; not counted
        for conversation in json.loads((HERE / "questions.json").read_text(encoding="utf-8"))["conversations"]:
            session = None
            for q in conversation:
                seen.clear()
                t0 = time.monotonic()
                r = client.post("/api/qa", json={"repo_key": KEY, "question": q["q"], "session_id": session, "cloud_consent": chosen.id})
                body = r.json()
                session = body.get("session_id")
                cites = [f"{c['filename']}:{c['line_start']}-{c['line_end']}" for c in body.get("citations", [])]
                rows.append({"id": q["id"], "model": chosen.id, "status": r.status_code, "mode": body.get("mode"), "reason": body.get("reason"), "total_seconds": round(time.monotonic() - t0, 2),
                             **seen, "final": body.get("answer"), "sources": cites, "valid_sources": all((folder / "files" / c.rsplit(":", 1)[0]).is_file() for c in cites),
                             "deciding_file_cited": all(any(c.startswith(f) for c in cites) for f in q["code"]) if q["code"] else None})
                print(q["id"], rows[-1]["mode"], rows[-1].get("model_seconds"), flush=True)
    out = HERE / "results" / f"{chosen.model.replace(':', '_')}.jsonl"
    out.parent.mkdir(exist_ok=True)
    out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    times = sorted(r["model_seconds"] for r in rows if r.get("model_seconds") is not None)
    print(json.dumps({"questions": len(rows), "answered": sum(r["mode"] == "answer" for r in rows), "no_model_answer": sum(r["mode"] == "evidence_only" for r in rows),
                      "refused_by_guard": sum(bool(r.get("refused")) for r in rows), "deciding_file_cited": f"{sum(r['deciding_file_cited'] is True for r in rows)}/{sum(r['deciding_file_cited'] is not None for r in rows)}",
                      "model_seconds_median": statistics.median(times) if times else None, "model_seconds_max": times[-1] if times else None,
                      "failed_requests": sum(len((r.get("call") or {}).get("failed", [])) for r in rows), "written": str(out)}, indent=1))


if __name__ == "__main__":
    main()
