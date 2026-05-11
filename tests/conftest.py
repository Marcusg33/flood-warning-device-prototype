import threading
import time

import pytest
import uvicorn
from fastapi.testclient import TestClient

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import server as srv
from server import app


@pytest.fixture(autouse=True)
def reset_state():
    """Reset global server state before every test."""
    from datetime import datetime, timezone
    srv.state["scenario"] = "all_clear"
    srv.state["changed_at"] = datetime.now(timezone.utc).isoformat()
    srv.state["change_id"] = 1
    srv.state["acked"] = set()
    yield
    srv.state["scenario"] = "all_clear"
    srv.state["change_id"] = 1
    srv.state["acked"] = set()


@pytest.fixture(scope="session")
def client():
    return TestClient(app, raise_server_exceptions=True)


@pytest.fixture(scope="session")
def live_server_url():
    """Start a real uvicorn server for Playwright tests (session-scoped)."""
    config = uvicorn.Config(app, host="127.0.0.1", port=8766, log_level="error")
    server_inst = uvicorn.Server(config)
    thread = threading.Thread(target=server_inst.run, daemon=True)
    thread.start()
    # Wait until the server accepts connections
    import socket
    for _ in range(30):
        try:
            s = socket.create_connection(("127.0.0.1", 8766), timeout=0.5)
            s.close()
            break
        except OSError:
            time.sleep(0.2)
    yield "http://127.0.0.1:8766"
    server_inst.should_exit = True
    thread.join(timeout=3)
