import subprocess
import sys

import wilga_tts_server


def test_version_is_set():
    assert wilga_tts_server.__version__


def test_main_prints_version():
    out = subprocess.run(
        [sys.executable, "-m", "wilga_tts_server"], capture_output=True, text=True, check=True
    )
    assert wilga_tts_server.__version__ in out.stdout
