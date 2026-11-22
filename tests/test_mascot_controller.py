"""Runs the mascot controller's JavaScript tests (tests/js/) so the verify command covers them."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

JS_TESTS = Path(__file__).resolve().parent / "js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_controller_js_suite_passes() -> None:
    files = sorted(str(p) for p in JS_TESTS.glob("*.test.js"))
    assert files
    result = subprocess.run(
        ["node", "--test", *files], capture_output=True, text=True, timeout=60, check=False
    )
    assert result.returncode == 0, result.stdout[-3000:] + result.stderr[-2000:]
