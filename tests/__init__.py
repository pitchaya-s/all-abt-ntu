"""Tests for all-abt-ntu.

Importing this package points machine-local state at a throwaway directory. A
command under test, such as saving or deleting credentials, removes the saved
Microsoft browser profiles there, and a test that forgot to isolate the state
directory would otherwise remove the sign-in of whoever runs the tests. No live
probe uses that state; one that needs the real profile must restore the
variables itself.
"""

import atexit
import os
import shutil
import tempfile

_state = tempfile.mkdtemp(prefix="all-abt-ntu-test-state-")
atexit.register(shutil.rmtree, _state, ignore_errors=True)
os.environ["XDG_STATE_HOME"] = os.environ["LOCALAPPDATA"] = _state
