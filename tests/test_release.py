"""Tests of the release workflow and of scripts/is_newest_tag.sh, its check before Docker Hub."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).parent.parent
SCRIPT = ROOT / "scripts" / "is_newest_tag.sh"
RELEASED = ["v0.1.0", "v0.2.0", "v0.3.0", "v0.3.1"]


def is_newest(tag, tags):
    """Run the script as the workflow does, on `git ls-remote --tags --refs` output."""
    stdin = "".join(f"{index:040x}\trefs/tags/{name}\n" for index, name in enumerate(tags))
    result = subprocess.run(
        ["bash", str(SCRIPT), tag], input=stdin, capture_output=True, text=True, check=True
    )
    return result.stdout.strip()


def test_the_newest_tag_updates_docker_hub():
    assert is_newest("v0.3.1", RELEASED) == "true"


def test_a_rerun_after_a_newer_release_is_skipped():
    # v0.3.1's description job failed and is rerun after v0.3.2 was released: its saved
    # `latest` output is still true, but the check at run time sees v0.3.2.
    assert is_newest("v0.3.1", [*RELEASED, "v0.3.2"]) == "false"


def test_versions_compare_as_numbers():
    assert is_newest("v0.10.0", ["v0.9.0", "v0.10.0", "v0.2.0"]) == "true"
    assert is_newest("v0.9.0", ["v0.9.0", "v0.10.0", "v0.2.0"]) == "false"


def test_other_tags_do_not_count():
    assert is_newest("v0.3.1", [*RELEASED, "v0.4.0-rc.1", "v0.4.0+test", "docs-1"]) == "true"


def test_no_release_tags():
    assert is_newest("v0.1.0", []) == "false"


def test_the_workflow_gates_the_update_on_the_check():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert 'bash scripts/is_newest_tag.sh "$TAG" <<< "$tags"' in workflow
    assert (
        "      - if: steps.newest.outputs.newest == 'true'\n"
        "        uses: peter-evans/dockerhub-description@"
    ) in workflow


def test_pypi_is_published_by_trusted_publishing_after_the_image():
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    job = workflow.split("\n  pypi:\n", 1)[1].split("\n\n  ", 1)[0]
    assert "    needs: release\n" in job
    assert "      name: pypi\n" in job  # the environment the PyPI trusted publisher names
    assert "      id-token: write" in job
    assert "password" not in job and "secrets." not in job  # no token
    assert "      - uses: pypa/gh-action-pypi-publish@7245906" in job
