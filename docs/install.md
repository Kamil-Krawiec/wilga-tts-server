# Installation

The server runs from the Docker image (with Docker Compose, plain Docker or a systemd socket) or from source with uv. Every way needs an API key, and the first start downloads the models (about 50 MB).

## API key

Every request except `GET /healthz` needs the API key as a Bearer token. Create one first, in the shell where you run the commands below (any long random string of letters, digits and `._~+/-` works):

```sh
export API_KEY=$(openssl rand -hex 32)
```

## Images

Each release is published for amd64 and arm64 under two names with the same content:

- Docker Hub: `kamilkrawiec/wilga-tts-server`
- GitHub Container Registry: `ghcr.io/kamil-krawiec/wilga-tts-server`

| Tag | Points to |
|---|---|
| `latest` | The newest release |
| `0.1` | The newest `0.1.x` release |
| `0.1.0` | Exactly that release |

The container runs as uid 1000. The image and the model weights it downloads are for non-commercial use only (see [NOTICE.md](../NOTICE.md)).

## Docker Compose

Save this as `compose.yaml` in an empty folder (or download it with `curl -fsSLO https://raw.githubusercontent.com/Kamil-Krawiec/wilga-tts-server/master/compose.yaml`):

```yaml
# Start next to this file: mkdir -p output && API_KEY=<your key> docker compose up -d
# (or put API_KEY=... in a .env file next to this one). MCP `speak` saves files to ./output.
# The port is published on 127.0.0.1 only. To reach it from other machines, put a TLS reverse proxy
# in front rather than publishing it on all interfaces.
services:
  wilga-tts:
    image: kamilkrawiec/wilga-tts-server:latest
    environment:
      API_KEY: ${API_KEY:?set API_KEY}
      OUTPUT_HOST_DIR: ${PWD}/output # so `speak` answers with the path on this machine
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - data:/data # models, downloaded on the first start
      - ./output:/output # files saved by the MCP tool `speak`
    restart: unless-stopped
    cap_drop: [ALL]
    security_opt: [no-new-privileges:true]
    healthcheck:
      test: [CMD, python, -c, "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz')"]
      interval: 30s
      timeout: 10s
      start_period: 10m # the first start downloads the models
      start_interval: 5s

volumes:
  data:
```

Then start it in that folder, in the same shell as the key:

```sh
echo "API_KEY=$API_KEY" > .env
mkdir -p output
docker compose up -d
```

The `.env` file keeps the key for later `docker compose` commands. The compose file publishes the port on `127.0.0.1` only, drops all capabilities, keeps the models in the named volume `data` and mounts `./output` for the files saved by the MCP tool `speak`. It sets `OUTPUT_HOST_DIR` to that folder, so `speak` answers with paths on your machine. Run `docker compose` in the folder with `compose.yaml`, as `${PWD}` names that folder.

The container runs as uid 1000, so `output` must be writable by it. On Linux that is the case when your own uid (`id -u`) is 1000. Otherwise give uid 1000, and no one else, write access with `setfacl -m u:1000:rwx output` (from the `acl` package); you keep yours, and other local users cannot replace the files. On a filesystem without ACLs, use `sudo chown 1000 output` instead, and delete old files with `sudo`. Do not make the folder writable by everyone (`chmod a+w`): any local user could then swap a file before your agent reads it. On a shared machine, uid 1000 on the host is a real user too, who gets the same access. If `output` is missing, Docker creates it owned by root and `speak` fails with "Permission denied".

To update to the newest release later, run this next to `compose.yaml`; the volume, and with it the models, is kept:

```sh
docker compose pull && docker compose up -d
```

## Docker

In the same shell as the key:

```sh
docker run -d --name wilga-tts -e API_KEY=$API_KEY -p 127.0.0.1:8000:8000 \
  -v wilga-data:/data -v wilga-output:/output kamilkrawiec/wilga-tts-server
```

For the GHCR copy, use `ghcr.io/kamil-krawiec/wilga-tts-server` as the image name.

## Build the image yourself

Docker can build the image straight from the Git repository, under the name the compose file and the examples use:

```sh
docker build -t kamilkrawiec/wilga-tts-server:latest https://github.com/Kamil-Krawiec/wilga-tts-server.git
```

This builds `master`; append `#v0.1.0` to the URL to build a release. `docker compose up` uses the local image as long as it exists, but `docker compose pull` replaces it with the published one.

## From source with uv

Needs [uv](https://docs.astral.sh/uv/) and, for `mp3` and `opus`, `ffmpeg` on `PATH`. In the same shell as the key:

```sh
git clone https://github.com/Kamil-Krawiec/wilga-tts-server.git
cd wilga-tts-server
uv sync
uv run python -m wilga_tts_server
```

Started this way, the server listens on all IPv4 interfaces (`0.0.0.0`) on `PORT`, so other machines can reach it unless a firewall blocks the port. It runs in the foreground, so send requests from a second terminal, after `export API_KEY=` with the same key. Without `DATA_DIR` the models go to the Hugging Face cache (`~/.cache/huggingface/hub`), and MCP files to `./output`. All settings are in [configuration.md](configuration.md).

## First request

The server accepts connections only once the models are loaded, so until then `curl` reports a refused or reset connection. Wait until `/healthz` answers `{"status":"ok"}`, then synthesize:

```sh
until curl -sf http://127.0.0.1:8000/healthz; do sleep 2; done
curl http://127.0.0.1:8000/v1/audio/speech \
  -H "Authorization: Bearer $API_KEY" -H "Content-Type: application/json" \
  -d '{"model": "wilga", "voice": "marta", "input": "Dzień dobry! Spotkanie jest o 14:30."}' \
  -o hello.wav
```

The full API is in [api.md](api.md), the MCP tools in [mcp.md](mcp.md).

## systemd socket activation

[`systemd/`](../systemd/) has a Podman Quadlet unit and a socket unit: systemd listens on `127.0.0.1:8000` and starts the container on the first connection. Installation steps are in the comments at the top of [`wilga-tts.container`](../systemd/wilga-tts.container).

## Offline and air-gapped use

After the first start the models are in the data volume, and the server starts without network access. To run on a machine that never goes online:

1. Start the server once on a machine with internet, so the `data` volume (or `DATA_DIR`) holds the models.
2. Copy the volume or directory to the offline machine.
3. Set `HF_HUB_OFFLINE=1`, so the server uses the cache without trying the network.
