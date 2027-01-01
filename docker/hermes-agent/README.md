# Hermes Agent

[Hermes Agent](https://github.com/NousResearch/hermes-agent) provides an AI agent
through the gateway's Webapp, CLI, and Discord gateway.

- **Image**: `nousresearch/hermes-agent:v1.1.2`
- **Web UI**: `https://hermes-agent.<TRAEFIK_BASE_DOMAIN>` (gateway Webapp, port `9120`)

The gateway serves the
[Webapp](https://hermes-agent.nousresearch.com/docs/user-guide/docker#running-the-webapp)
configured in `managed-config.yaml`, which is mounted as the managed config
layer and overrides `webapp.*` in the data directory's `config.yaml`. The
deprecated standalone Web Dashboard (`HERMES_DASHBOARD`, port `9119`) is not
used. The Webapp reuses the `HERMES_DASHBOARD_BASIC_AUTH_*` sign-in variables.

## Setup

1. Create a Discord bot, enable its Message Content Intent, invite it to the
   server, and obtain its token and your Discord user ID. See the upstream
   [Discord setup guide](https://hermes-agent.nousresearch.com/docs/user-guide/messaging/discord).
2. On the Docker host, find Traefik's current address on `proxynet`:

   ```bash
   docker inspect -f '{{with index .NetworkSettings.Networks "proxynet"}}{{.IPAddress}}{{end}}' traefik
   ```

3. Set that single IP as `HERMES_TRUSTED_PROXY`. Hermes needs it to trust
   Traefik's HTTPS forwarding headers and set secure login cookies. Do not use
   a whole network: other containers on it could spoof forwarded headers.
4. For a standalone deployment, copy `.env.example` to `.env`, fill in all
   values, and run `docker compose up -d`. On dh02, Terraform supplies the
   environment values. Portainer remains the current stack owner until its
   stack is removed; only then enable `TF_VAR_enable_hermes_agent` in
   `terraform/arcane/.envrc`. Do not enable both stack owners at once. See the
   [Arcane migration notes](../../terraform/arcane/README.md) for cutover steps.
5. Sign in at the web UI with the dashboard username and password. Configure
   a model provider and credentials through the Webapp or `hermes setup`
   before chatting.

The Traefik address can change when its container is recreated. If it changes,
update `HERMES_TRUSTED_PROXY` and redeploy Hermes before using the Webapp;
otherwise its login cookies may not be marked secure. The Webapp authenticates
direct access from other `proxynet` containers too; do not publish its port.

## Moving from the Web Dashboard

Earlier revisions ran the deprecated dashboard with `HERMES_DASHBOARD=true` on
port `9119`. After redeploying this revision, which recreates the container
without it, verify the move:

```bash
docker exec hermes-agent hermes webapp --status
docker exec hermes-agent hermes gateway migrate --backends
```

`webapp --status` should report it is serving; if it says the gateway is not
running, wait a few seconds and retry. The dry run should find no old backend
left. Do not run `--apply` in the container: it edits nothing there and exits
`6`. Open the Web UI in a browser; each browser must sign in once more with
the same username and password. Reload any tab left open from the dashboard.

## CLI

On the Docker host, start an interactive session or setup:

```bash
docker exec -it hermes-agent hermes
docker exec -it hermes-agent hermes setup
```

The container persists configuration, credentials, sessions, and agent data in
`${DOCKER_BASE_PATH}/hermes-agent`. Protect and back up this directory. The
Webapp password and Discord token are present in container environment
variables. Portainer-managed values are stored in Portainer/Terraform state.
After cutover, Arcane will provide them through write-only global variables,
avoiding Terraform state storage. Arcane still writes decrypted values to
`.env.global` in its projects directory on dh02 as plaintext. Restrict access
to those systems.

Hermes can run commands inside its container. This stack does not mount the
Docker socket or host workspaces; review agent tools, permissions, and
[security guidance](https://hermes-agent.nousresearch.com/docs/user-guide/security)
before granting additional access.
