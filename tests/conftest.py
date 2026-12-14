import os
import sys
import tempfile
from pathlib import Path

# every test run gets its own empty data folder, no brain, no network
_tmp = tempfile.mkdtemp(prefix="pip-test-")
os.environ.update(DATA_DIR=_tmp, LLM_ENABLED="false", UPDATE_CHECK_MINUTES="0", WEATHER="off")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
