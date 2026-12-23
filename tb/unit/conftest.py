"""Makes unit_util and the block test folders importable, here and in the
simulator process that runs the cocotb tests."""

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
_paths = [str(HERE), *sorted(str(d) for d in HERE.iterdir() if d.is_dir())]
sys.path[:0] = _paths
os.environ["PYTHONPATH"] = os.pathsep.join([*_paths, *filter(None, [os.environ.get("PYTHONPATH")])])
