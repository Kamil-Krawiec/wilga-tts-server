#!/usr/bin/env bash
# Prints "true" if the tag given as $1 is the newest plain version tag (vX.Y.Z) among the tags on
# stdin, else "false". Stdin is `git ls-remote --tags --refs origin` output or one tag per line.
# The release workflow runs it right before updating Docker Hub, so a rerun of an older release
# (whose saved `latest` output is still true) does not overwrite the page of a newer one.
set -euo pipefail
newest=$(sed 's#.*refs/tags/##' | { grep -E '^v[0-9]+\.[0-9]+\.[0-9]+$' || true; } | sort -V | tail -n 1)
if [[ "$1" == "$newest" ]]; then echo true; else echo false; fi
