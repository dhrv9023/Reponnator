import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.resolve()))

from utils.tls import use_system_trust_store  # noqa: E402

# Same TLS setup as main.py / api/main.py, so model downloads work behind
# HTTPS-inspecting antivirus or proxies.
use_system_trust_store()
