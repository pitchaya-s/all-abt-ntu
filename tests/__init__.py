"""Keep test configuration and saved browser state in a temporary directory."""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

# Opt-in live probes put these back to reuse the saved Microsoft sign-in.
SAVED_STATE = {
    name: os.environ.get(name) for name in ("XDG_STATE_HOME", "LOCALAPPDATA")
}

_root = Path(tempfile.mkdtemp(prefix="all-abt-ntu-tests-"))
atexit.register(shutil.rmtree, _root, ignore_errors=True)
os.environ["XDG_CONFIG_HOME"] = os.environ["APPDATA"] = str(_root / "config")
os.environ["XDG_STATE_HOME"] = os.environ["LOCALAPPDATA"] = str(_root / "state")
