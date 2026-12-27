import os
import tempfile
from pathlib import Path

# Must run before `app.config` is imported: point the database at a throwaway folder.
TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="comic-study-test-"))
os.environ["DATA_DIR"] = str(TEST_DATA_DIR)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
