# Arcane

Arcane is the active Docker and GitOps manager on dh02. It manages enabled
projects locally and on dh01 through the remote agent. Portainer is stopped
and retained for rollback.

The manager image is pinned to `ghcr.io/getarcaneapp/manager:v3.2.0`.
The community Terraform provider is tested against Arcane 3.0.1, so validate
compatibility with this version before migrating services.

## Bootstrap on dh02

Arcane must be running before its Terraform workspace can connect. Bootstrap it
outside both managers to avoid a dependency on either one:

1. Copy `.env.example` to `.env`. Set the domain, data path, UID and GID.
   Generate `ARCANE_ENCRYPTION_KEY` with `openssl rand -hex 32`, store it in
   Bitwarden, and keep a backup. Losing it can make encrypted data unreadable.
2. Set `ARCANE_TRUSTED_PROXIES` to Traefik's address or subnet in CIDR
   notation. Inspect `proxynet` on dh02 to find the appropriate value; trust
   only the proxy addresses needed.
3. Ensure `proxynet` exists. Create the data and project directories under
   `${DOCKER_BASE_PATH}/arcane` with restrictive permissions and ownership
   matching `PUID` and `PGID`; Arcane needs write access to both. Then run
   `docker compose up -d` from this directory on dh02.
4. Visit `https://arcane.<your-domain>`. The initial username is `arcane`.
   Retrieve the generated password from `/app/data/initial-admin-password`
   inside the container and change it at first login.
5. Create an API key and store it in Bitwarden. Continue with the
   [Terraform workspace](../../terraform/arcane/README.md).

The data and project directories are under `${DOCKER_BASE_PATH}/arcane`.
Back up both and the encryption key. Restrict their host permissions: project
environment files may contain plaintext secrets.

Arcane's `ARCANE_FILE_PERM` is set to `0600`, so newly created files are
readable and writable only by the Arcane process owner. This setting applies to
all files Arcane creates, not only `.env.global`; keep `PUID` and `PGID`
consistent with the owner of the data and project directories. Arcane preserves
the current mode when updating `.env.global`, so set the existing
`${DOCKER_BASE_PATH}/arcane/projects/.env.global` to `0600` once on dh02.

Arcane has access to the Docker socket, equivalent to administrative access
to the host. Restrict access to its UI and API. Do not enable its automatic
image updates while Watchtower manages the same containers.

## Independent Git pin updater

The optional updater runs outside Arcane on each host. It checks `main` hourly
and applies only the image pin, not other Compose changes. It deploys only when
the manager and agent pins in the same commit match. **The current pins do not
match**, so update and review both pins together before expecting a deployment.
Check release notes and Terraform provider compatibility first.

The two timers are independent: upgrades can happen in either order and may
temporarily run different versions. They do not coordinate or verify remote
agent connectivity. The updater excludes each Arcane container from Watchtower
to avoid competing updates, and requires a running Compose-managed container.

### Installation on each host

Install from a reviewed checkout containing the updater files. Python 3,
PyYAML (`python3-yaml`), Git, Docker Compose, and a user systemd instance are
required. The user must have Docker access and write access to the bootstrap
directory and its `.env`. Both grant sensitive host access; protect the user's
account and these files.

From `docker/arcane` in the checkout, install the same files on each host:

```bash
mkdir -p ~/.local/lib/arcane-git-updater ~/.config/systemd/user ~/.config/arcane-git-updater
install -m 755 update-from-git.py ~/.local/lib/arcane-git-updater/
install -m 644 arcane-git-updater@.service arcane-git-updater@.timer ~/.config/systemd/user/
```

Create `~/.config/arcane-git-updater/manager.env` on the manager host or
`~/.config/arcane-git-updater/agent.env` on the agent host, containing:

```ini
ARCANE_COMPOSE_DIR=/absolute/path/to/bootstrap-directory
ARCANE_COMPOSE_PROJECT=existing-compose-project-name
```

Use the directory containing the existing `docker-compose.yml` and `.env`,
and the running container's existing Compose project name. Use an absolute
path, not `$HOME`, in the environment file. Do not put credentials in it.
Then enable lingering for the user so the timer runs without an active login,
and enable the appropriate instance:

```bash
loginctl enable-linger "$(id -un)"
systemctl --user daemon-reload
systemctl --user enable --now arcane-git-updater@manager.timer
# On the agent host use arcane-git-updater@agent.timer instead.
```

Installation and enabling the timer change the host and require explicit
approval. The timer may deploy automatically once matching pins are merged.
Changes to the updater itself require reinstalling its files on both hosts.

### Operation and recovery

The updater writes `docker-compose.override.yml` beside the bootstrap Compose
file. Do not edit or commit this generated file. Regular `docker compose`
commands in that directory automatically use it; commands with explicit
`-f` options must include it. An existing unmanaged override blocks updates.
The base Compose and `.env` are not modified.

Inspect the timer and logs with `systemctl --user list-timers` and
`journalctl --user -u arcane-git-updater@manager.service` (use `agent` on the
agent host). The manager must report healthy; the agent check only confirms
the container is running. Verify its **Online** status in Arcane separately.

If a deployment fails or is interrupted, the updater stops retrying and leaves
`~/.local/state/arcane-git-updater/<role>/pending` and a
`previous-override.yml` in that directory. Investigate the logs, container
health and backups before manual recovery; database migrations can make a
version rollback unsafe. After resolving the issue and verifying the running
container, remove the `pending` file to allow another attempt. The timer does
not automatically roll back.
