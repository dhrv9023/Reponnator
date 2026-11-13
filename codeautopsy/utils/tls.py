"""
utils/tls.py — Use the operating system's certificate store for HTTPS.

Antivirus HTTPS scanning and corporate proxies re-sign traffic with a root CA
that is installed in the OS store but not in certifi's bundle, so `requests`
(PyGithub, Gemini REST) fails with CERTIFICATE_VERIFY_FAILED. truststore
makes Python's ssl module verify against the OS store instead.
"""

import logging

logger = logging.getLogger(__name__)


def use_system_trust_store() -> None:
    try:
        import truststore
    except ImportError:
        logger.debug("truststore not installed; using certifi's CA bundle")
        return
    truststore.inject_into_ssl()
