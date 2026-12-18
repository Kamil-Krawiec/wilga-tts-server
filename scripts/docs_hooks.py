"""MkDocs hooks for the docs site (mkdocs.yml).

The Markdown stays readable on GitHub; these hooks adapt it to the site at build time:

- README.md, SECURITY.md and CHANGELOG.md become the pages index.md, security.md and changelog.md.
- Links to the site itself (the README uses them) become relative, so `mkdocs build --strict` checks
  them; links from those files into docs/ drop the `docs/` prefix; links to other repository files
  (outside docs/) go to GitHub.
- Every link to an .mp3 file gets an audio player in front of it.
"""

import logging
import posixpath
import re
from pathlib import Path

from mkdocs.structure.files import File

REPO = "https://github.com/Kamil-Krawiec/wilga-tts-server"
ROOT_PAGES = {"README.md": "index.md", "SECURITY.md": "security.md", "CHANGELOG.md": "changelog.md"}
LINK = re.compile(r"\]\(([^)\s]+)\)")  # target of an inline Markdown link or image
MP3_LINK = re.compile(r'<a href="([^"]+\.mp3)">')
PLAYER = (
    '<audio controls preload="none" src="{}" style="height:2rem;vertical-align:middle"></audio> '
)

log = logging.getLogger("mkdocs.hooks.docs")


def on_files(files, config):
    root = Path(config.config_file_path).parent
    for src, page in ROOT_PAGES.items():
        files.append(File.generated(config, page, abs_src_path=str(root / src)))
    return files


def on_page_markdown(markdown, page, config, files):
    root = Path(config.config_file_path).parent.resolve()
    docs = Path(config.docs_dir).resolve()
    src_dir = Path(page.file.abs_src_path).resolve().parent
    page_dir = posixpath.dirname(page.file.src_uri)

    def relative(src_uri, anchor):
        return posixpath.relpath(src_uri, page_dir or ".") + (f"#{anchor}" if anchor else "")

    def fix(match):
        url, _, anchor = match.group(1).partition("#")
        if url.startswith(config.site_url):
            path = url.removeprefix(config.site_url).strip("/")
            options = [path, f"{path}.md", f"{path}/README.md"] if path else ["index.md"]
            for option in options:
                if files.get_file_from_path(option):
                    return f"]({relative(option, anchor)})"
            log.warning("%s: link to a page the site does not have: %s", page.file.src_uri, url)
            return match.group(0)
        if not url or ":" in url:  # an anchor on this page, another site or mailto:
            return match.group(0)
        target = (src_dir / url).resolve()
        if target.is_relative_to(docs):
            return f"]({relative(target.relative_to(docs).as_posix(), anchor)})"
        if target.is_relative_to(root) and target.exists():
            path = target.relative_to(root).as_posix()
            if path in ROOT_PAGES:
                return f"]({relative(ROOT_PAGES[path], anchor)})"
            kind = "tree" if target.is_dir() else "blob"
            return f"]({REPO}/{kind}/master/{path}" + (f"#{anchor}" if anchor else "") + ")"
        if not src_dir.is_relative_to(docs):
            # A root page: MkDocs would resolve the link from docs/ and could find a namesake there
            # (api.md -> docs/api.md), although the link is broken on GitHub.
            log.warning("%s: link to a missing file: %s", page.file.src_uri, url)
        return match.group(0)  # broken: --strict reports it

    return LINK.sub(fix, markdown)


def on_page_content(html, page, config, files):
    return MP3_LINK.sub(lambda m: PLAYER.format(m.group(1)) + m.group(0), html)
