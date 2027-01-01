"""The generated address files match retrochipmap."""

import subprocess
import sys

from kimdos.build import ROOT


def test_kim1_files_are_current():
    cmd = ["make", "-s", "-C", str(ROOT), f"PYTHON={sys.executable}"]
    subprocess.run([*cmd, "KIM1_ARGS=--check", "kim1"], check=True)
