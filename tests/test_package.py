"""The wheel and sdist published to PyPI: only the server, its page and the licenses."""

import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

import wilga_tts_server

ROOT = Path(__file__).parent.parent
VERSION = wilga_tts_server.__version__
MODULES = [
    "__init__.py",
    "__main__.py",
    "api.py",
    "config.py",
    "mcp_server.py",
    "sounds.py",
    "synthesis.py",
]
FILES = [
    *MODULES,
    "playground.html",
    *(f"sounds/{path.name}" for path in (ROOT / "src/wilga_tts_server/sounds").glob("*.wav")),
]


@pytest.fixture(scope="module")
def dist(tmp_path_factory):
    if not shutil.which("uv"):
        pytest.skip("uv is not on PATH")
    out = tmp_path_factory.mktemp("dist")
    subprocess.run(["uv", "build", "--quiet", "-o", str(out), str(ROOT)], check=True)
    return out


def test_wheel_has_the_package_the_page_and_the_licenses_only(dist):
    wheel = dist / f"wilga_tts_server-{VERSION}-py3-none-any.whl"  # the version in the name
    names = set(zipfile.ZipFile(wheel).namelist())
    info = f"wilga_tts_server-{VERSION}.dist-info"
    assert names == {
        *(f"wilga_tts_server/{name}" for name in FILES),
        *(f"{info}/{name}" for name in ["METADATA", "WHEEL", "entry_points.txt", "RECORD"]),
        f"{info}/licenses/LICENSE",
        f"{info}/licenses/NOTICE.md",
    }
    entry_points = zipfile.ZipFile(wheel).read(f"{info}/entry_points.txt").decode()
    assert "wilga-tts-server = wilga_tts_server.__main__:main" in entry_points


def test_sdist_has_no_tests_docs_or_local_files(dist):
    with tarfile.open(dist / f"wilga_tts_server-{VERSION}.tar.gz") as sdist:
        names = {name.split("/", 1)[1] for name in sdist.getnames() if "/" in name}
    assert names == {
        *(f"src/wilga_tts_server/{name}" for name in FILES),
        *("README.md", "CHANGELOG.md", "LICENSE", "NOTICE.md", "pyproject.toml", "PKG-INFO"),
        ".gitignore",
    }
