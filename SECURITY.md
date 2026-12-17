# Security policy

## Supported versions

The project is a work in progress. Only the latest release (and `master`) receives security fixes.

## Reporting a vulnerability

Please do **not** open a public issue. Report privately through GitHub: **Security** tab, then **Report a vulnerability** (private security advisory) on this repository.

Include what you found, steps to reproduce, affected version and impact. You can expect an initial answer within about 7 days. This is a volunteer project, so fix times vary; we will keep you informed and credit you if you wish.

## Scope notes

The server is meant to run on your own machine or network. Always set `API_KEY`, keep the port bound to `127.0.0.1` unless you add your own protection, and do not expose it to the internet without a reverse proxy with TLS.
