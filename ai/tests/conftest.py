import pytest
from storekit import new_db


@pytest.fixture
def db(tmp_path):
    return new_db(tmp_path / "bhl.db")
