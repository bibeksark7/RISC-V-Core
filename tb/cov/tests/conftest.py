"""Makes the scripts importable for the tests of the code coverage report."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
