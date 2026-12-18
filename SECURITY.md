# Security policy

## Supported versions

Only the latest release and `master` receive security fixes.

## Reporting a vulnerability

Please do **not** open a public issue. Report privately through GitHub: **Security** tab, then **Report a vulnerability** (private security advisory) on this repository.

Include what you found, steps to reproduce, affected version and impact. You can expect an initial answer within about 7 days. This is a volunteer project, so fix times vary; we will keep you informed and credit you if you wish.

## How the server is protected

- **One key, fail-closed.** `API_KEY` protects the API, `/docs` and `/mcp`, compared in constant time. Without a usable key the server answers 503 to everything except `/healthz`, `/playground` (a static page that holds no data and asks for the key) and `/`, which only redirects to it.
- **No key only on loopback.** A server started without `API_KEY` while it listens on a loopback address (`127.0.0.1`, `::1`) needs no key, and logs a warning saying so. It then refuses requests whose `Host` is not `localhost` or a loopback address, so a web page cannot reach it by pointing its own name at `127.0.0.1` (DNS rebinding). On any other address, including `0.0.0.0` in the Docker image, a missing key still means 503. `--stdio` has no network side at all.
- **Local by default.** Started directly (`uvx`, `python -m`), the server listens on `127.0.0.1`. The compose file and the systemd socket listen on `127.0.0.1` too. To reach the server from other machines, put a reverse proxy with TLS in front of it rather than publishing the port on all interfaces.
- **Browsers.** `/mcp` rejects requests whose `Origin` is not in `ALLOWED_ORIGINS`, which stops web pages (including DNS rebinding) from driving it. The playground page loads nothing from elsewhere and may connect only to this server (Content Security Policy); the key typed into it stays in the page.
- **Least privilege.** The container runs as uid 1000; the compose file drops all capabilities and sets `no-new-privileges`.
- **Privacy.** Request text is never logged. Error messages do not echo it.
- **Files.** MCP output stays in `OUTPUT_DIR` and never overwrites a file. Retention (off by default) deletes old files by name pattern (`wilga-*` with an audio extension), not by who wrote them, so keep `OUTPUT_DIR` for this server only.
- **Load.** Input length and the number of requests in progress are bounded (`MAX_INPUT_CHARS`, `MAX_QUEUE`).

Settings named in `CAPITALS` are described in [docs/configuration.md](docs/configuration.md).

## Scope notes

The server is meant to run on your own machine or network. Set `API_KEY` unless the server listens on `127.0.0.1` only, keep the port bound to `127.0.0.1` unless you add your own protection, and do not expose it to the internet without a reverse proxy with TLS.
