"""
tests/browser_server.py — the backend for the browser checks (codeautopsy-web/scripts/browser-check.mjs).

Serves two fixture repositories from a new temporary data folder on 127.0.0.1:8000, with stories written by
``RestatingModel`` (shown in the UI as a development fixture).  No real repository data, no provider, no API key.

    python -m tests.browser_server          (from codeautopsy/; Ctrl+C to stop)
"""

from __future__ import annotations

import os
import shutil
import tempfile

_TMP = tempfile.mkdtemp(prefix="codeautopsy-browser-")
os.environ["CODEAUTOPSY_DATA_ROOT"] = _TMP                    # before config is imported anywhere
os.environ["CACHE_DIR"] = os.path.join(_TMP, "cache")
for _key in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GROQ_API_KEY", "GITHUB_TOKEN"):
    os.environ[_key] = ""                                      # load_dotenv never overrides an existing variable

import uvicorn                                                 # noqa: E402

import config                                                  # noqa: E402
from parsing.parse_orchestrator import parse_repository        # noqa: E402
from story import pipeline                                     # noqa: E402
from tests.blueprint_fixtures import MONOREPO, make_repo       # noqa: E402
from tests.story_fixtures import LEDGER, RestatingModel        # noqa: E402

MISLEADING = (("choices", "The code stores its entries in PostgreSQL.", "observed", "sqlite"),)
REPOS = {"monorepo": ({**MONOREPO, "README.md": "# Shop monorepo\n\nA React frontend and a Flask API in one repository.\n"}, ()),
         "ledger": (LEDGER, MISLEADING)}

if __name__ == "__main__":
    for name, (files, extra) in REPOS.items():
        folder = make_repo(config.DATA_DIR, files, name=name)
        parse_repository(folder, force_reparse=True)
        story = pipeline.generate_story(folder, client=RestatingModel(extra))
        print(f"seeded {folder.name}: {story.status}, {story.counts['claims']} claims, {len(story.rejected)} rejected")
    pipeline._default_client = RestatingModel                  # "Regenerate" in the UI uses the same stand-in
    from api.main import app
    try:
        uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
    finally:
        shutil.rmtree(_TMP, ignore_errors=True)
