"""Load a caller-specified fork runtime; never discover personal profiles."""
import os
from pathlib import Path
import sys
import unittest

_dll_handles = []


def load_fork():
    value = os.environ.get("ANKI_APP_DIR")
    if not value:
        raise unittest.SkipTest("Set ANKI_APP_DIR to run tests against the RWKV fork")
    root = Path(value).resolve()
    packages = root / "app_packages"
    if not packages.is_dir():
        raise RuntimeError("ANKI_APP_DIR must contain app_packages")
    if os.name == "nt":
        for path in (root, packages / "pywin32_system32"):
            if path.is_dir():
                _dll_handles.append(os.add_dll_directory(str(path)))
    sys.path[:0] = [str(path) for path in (
        packages, packages / "win32", packages / "win32/lib") if path.is_dir()]
