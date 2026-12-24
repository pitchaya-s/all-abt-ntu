"""Run an installed Python module without importing from the working directory."""

import subprocess
import sys

# `python -m` searches the working directory first, so a json.py there would run in
# place of the real module. A shell or MCP client can start this process in any
# folder, including one whose files are not trusted. Python 3.10 has no -P option.
_RUN = (
    "import sys; "
    "sys.path[:] = [entry for entry in sys.path if entry]; "
    "del sys.argv[0]; "
    "import runpy; "
    "runpy.run_module(sys.argv[0], run_name='__main__', alter_sys=True)"
)


def run_module(name: str, *arguments: str, **options) -> subprocess.CompletedProcess:
    """Run a module as `python -m` would, passing options to subprocess.run."""
    return subprocess.run([sys.executable, "-c", _RUN, name, *arguments], **options)
