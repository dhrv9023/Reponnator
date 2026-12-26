"""
tests/rag_fixtures.py — a small, fully offline repository for the RAG integration tests.

The source below is written for these tests (it only imitates the shape of a signing library).  It goes through the
production parse, chunk and embed pipelines into the temporary data folder, so no prior ``main.py ingest`` is needed.
Only the parts that need the network are replaced: the LLM, and the two optional reranking models, which the
pipeline already treats as "unavailable" when they cannot be loaded.  The embedding model is real.
"""

from __future__ import annotations

import socket

import config
from chunking.chunk_orchestrator import chunk_and_embed_repository
from parsing.parse_orchestrator import parse_repository
from tests.repo_fixtures import build_repo

OWNER, NAME = "fixture", "signing"

FILES = {
    "src/signing/__init__.py": '''
        """Sign values so that tampering can be detected."""
        from .serializer import Serializer
        from .signer import Signer
        ''',
    "src/signing/signer.py": '''
        """The Signer class: HMAC signatures for byte strings."""
        import hashlib
        import hmac


        class Signer:
            """Sign a value with a secret key and verify the signature later."""

            def __init__(self, secret_key: bytes, sep: bytes = b"."):
                self.secret_key = secret_key
                self.sep = sep

            def get_signature(self, value: bytes) -> bytes:
                """Return the HMAC-SHA256 signature of the value."""
                return hmac.new(self.secret_key, value, hashlib.sha256).hexdigest().encode()

            def sign(self, value: bytes) -> bytes:
                """Append the signature to the value."""
                return value + self.sep + self.get_signature(value)

            def verify_signature(self, value: bytes, signature: bytes) -> bool:
                """Compare signatures in constant time."""
                return hmac.compare_digest(self.get_signature(value), signature)

            def unsign(self, signed_value: bytes) -> bytes:
                """Return the original value, or raise if the signature does not match."""
                value, signature = signed_value.rsplit(self.sep, 1)
                if not self.verify_signature(value, signature):
                    raise ValueError("signature does not match")
                return value
        ''',
    "src/signing/serializer.py": '''
        """Serialize objects to JSON and sign the result."""
        import json

        from .signer import Signer


        class Serializer:
            """Turn an object into a signed JSON payload."""

            def __init__(self, secret_key: bytes):
                self.signer = Signer(secret_key)

            def dumps(self, obj) -> bytes:
                """Serialize and sign an object using the Signer."""
                return self.signer.sign(json.dumps(obj).encode())

            def loads(self, payload: bytes):
                """Verify the signature and deserialize."""
                return json.loads(self.signer.unsign(payload))
        ''',
}


class FakeLLM:
    """Deterministic stand-in for LLMClient.  Records every prompt so tests can check what retrieval delivered."""

    provider = "fake"
    model_name = "fake"
    last_usage = None

    def __init__(self):
        self.calls: list[tuple[str, str]] = []

    def generate(self, system_prompt, user_message, max_tokens=1000, temperature=0.1):
        self.calls.append((system_prompt, user_message))
        msg = user_message.lower()
        if "quantum entanglement" in msg:
            return "I am not sure. I couldn't find any relevant code for that module in the repository."
        if "what does it import" in msg:
            return "signer.py imports hmac and hashlib."
        if "what calls" in msg:
            return "The Signer class is used by Serializer in serializer.py."
        return "The Signer class in signer.py signs values and verifies each signature."

    def generate_short(self, prompt, max_tokens=100, temperature=0.1):
        return self.generate("", prompt, max_tokens, temperature)

    def get_model_info(self):
        return {"provider": "fake", "model_name": "fake", "is_local": True}


def build_indexed_repo() -> None:
    """Write, parse, chunk and embed the fixture repository under the temporary data folder."""
    repo = build_repo(config.DATA_DIR, FILES, owner=OWNER, name=NAME)
    parse_repository(repo, force_reparse=True)
    chunk_and_embed_repository(repo, force_rechunk=True)


def forbid_network(monkeypatch) -> None:
    """Fail any outbound connection that is not to this machine."""
    real_connect = socket.socket.connect

    def connect(sock, address):
        host = address[0] if isinstance(address, tuple) else ""
        if host not in ("", "127.0.0.1", "::1", "localhost"):
            raise ConnectionRefusedError(f"test isolation: outbound connection to {host} refused")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
