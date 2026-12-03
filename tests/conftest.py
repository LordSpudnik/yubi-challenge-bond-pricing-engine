import sys
from decimal import localcontext
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from yubi_bond._ctx import CTX  # noqa: E402


@pytest.fixture(autouse=True)
def exact_context():
    with localcontext(CTX):
        yield
