import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hx.config import Config, Endpoint, load_config  # noqa: E402

LIVE_URL = os.environ.get("HX_TEST_MODEL_URL", "http://127.0.0.1:8090/v1")


def live_server_ok() -> bool:
    import httpx
    try:
        return httpx.get(LIVE_URL.replace("/v1", "") + "/health", timeout=2, trust_env=False).status_code == 200
    except Exception:  # noqa: BLE001
        return False


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    os.environ["HX_HOME"] = str(tmp_path / "home")
    os.environ["HX_PROJECTS_DIR"] = str(tmp_path / "projetos")
    c = load_config()
    c.endpoints = [Endpoint(name="llamacpp", kind="llamacpp", base_url=LIVE_URL)]
    c.limits.task_timeout_s = 900
    c.ensure_dirs()
    return c
