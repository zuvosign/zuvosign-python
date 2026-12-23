from __future__ import annotations

import glob
import os
import py_compile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_examples_compile(tmp_path: object) -> None:
    files = sorted(glob.glob(os.path.join(ROOT, "examples", "*.py")))
    assert len(files) >= 5
    for f in files:
        py_compile.compile(f, cfile=os.path.join(str(tmp_path), os.path.basename(f) + "c"), doraise=True)
