"""Unit tests for scripts/docs_hooks.py, the link fixes of the docs site.

They need the docs dependency group: `uv run --group docs pytest tests/test_docs_hooks.py`.
Without it they are skipped; the Docs workflow runs them.
"""

import importlib.util
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

pytest.importorskip("mkdocs", reason="needs the docs group (uv run --group docs pytest)")

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "docs_hooks.py"
spec = importlib.util.spec_from_file_location("docs_hooks", SCRIPT)
hooks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hooks)

SITE = "https://kamil-krawiec.github.io/wilga-tts-server/"


def render_readme(markdown, caplog, pages=()):
    """Run the hook on `markdown` as if it were README.md, rendered as the page index.md."""
    config = SimpleNamespace(
        config_file_path=str(ROOT / "mkdocs.yml"), docs_dir=str(ROOT / "docs"), site_url=SITE
    )
    page = SimpleNamespace(
        file=SimpleNamespace(abs_src_path=str(ROOT / "README.md"), src_uri="index.md")
    )
    files = SimpleNamespace(get_file_from_path=lambda path: path if path in pages else None)
    with caplog.at_level(logging.WARNING, logger="mkdocs.hooks.docs"):
        return hooks.on_page_markdown(markdown, page, config, files)


def test_link_into_docs_drops_the_prefix(caplog):
    assert render_readme("[API](docs/api.md#voices)", caplog) == "[API](api.md#voices)"
    assert not caplog.records


def test_link_to_a_missing_root_file_warns_even_if_docs_has_a_namesake(caplog):
    # api.md is not at the repository root, so the link is broken on GitHub; MkDocs alone would
    # resolve it to docs/api.md and pass.
    assert render_readme("[API](api.md)", caplog) == "[API](api.md)"
    assert "link to a missing file: api.md" in caplog.text


def test_link_to_another_root_file_goes_to_github(caplog):
    expected = "[notice](https://github.com/Kamil-Krawiec/wilga-tts-server/blob/master/NOTICE.md)"
    assert render_readme("[notice](NOTICE.md)", caplog) == expected
    assert not caplog.records


def test_site_link_becomes_relative_or_warns(caplog):
    pages = {"install.md"}
    assert render_readme(f"[i]({SITE}install/#uv)", caplog, pages) == "[i](install.md#uv)"
    assert not caplog.records
    render_readme(f"[n]({SITE}nope/)", caplog, pages)
    assert "link to a page the site does not have" in caplog.text


def test_html_src_into_docs_drops_the_prefix(caplog):
    html = '<video controls src="docs/media/wilga-demo.mp4">'
    assert render_readme(html, caplog) == '<video controls src="media/wilga-demo.mp4">'
    assert not caplog.records


@pytest.mark.parametrize("path", ["docs/media/nope.vtt", "media/wilga-demo.pl.vtt"])
def test_html_src_of_a_missing_file_warns(path, caplog):
    render_readme(f'<track kind="captions" src="{path}">', caplog)
    assert f"src is not a file in docs/: {path}" in caplog.text
