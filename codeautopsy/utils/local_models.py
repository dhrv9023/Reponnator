"""
utils/local_models.py — load a small Hugging Face model from this computer when it is already here.

By name, every start asked huggingface.co first.  Without a connection that meant minutes of retries before the first answer, although
the model was on the disk.  The first start still downloads what is missing.
"""

import logging
from typing import Any, Callable

logger = logging.getLogger(__name__)


def load_model(repo_id: str, make: Callable[[str], Any]) -> Any:
    """``make(path)`` with the stored copy, or ``make(repo_id)``, which downloads it, when there is none or it is incomplete."""
    try:
        from huggingface_hub import snapshot_download
        return make(snapshot_download(repo_id, local_files_only=True))
    except Exception as exc:  # noqa: BLE001 - whatever is wrong with the stored copy, the normal way follows
        logger.info("No usable local copy of %s (%s); asking Hugging Face", repo_id, type(exc).__name__)
        return make(repo_id)
