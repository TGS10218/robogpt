"""Put both `rokey_p2_stream` namespace portions on the path for the stream tests.

The relay and the gateway are one module namespace (`compose.yaml` runs
`python3 -m rokey_p2_stream.relay` and `.gateway`) split across two directories,
because `services/stream_gateway` is AST-linted against `create_publisher` and
publishing is the relay's whole job. PEP 420 namespace packages make that split
work at runtime; the container image puts both on PYTHONPATH and this fixture
does the same for pytest.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STREAM_PORTIONS = (ROOT / "services" / "stream_gateway", ROOT / "services" / "stream_relay")

for portion in STREAM_PORTIONS:
    if str(portion) not in sys.path:
        sys.path.insert(0, str(portion))
