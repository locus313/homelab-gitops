# AGENTS.md

## Project Overview

`homelab-gitops` manages self-hosted services as code — Docker Compose stacks deployed via Arcane GitOps, and VMs provisioned by Terraform on a ScaleComputing HyperCore cluster and a Proxmox host.

**Hard rules:**
- Never use `latest` image tag — always pin to a specific semver tag
- Never hardcode paths — always use `${DOCKER_BASE_PATH}`
- Never hardcode domains — always use `${TRAEFIK_BASE_DOMAIN}`
- All service traffic routes through Traefik (exceptions documented below)
- `TZ` is always `America/Los_Angeles`

## Repository Structure

```
homelab-gitops/
├── docker/                  # Docker Compose service stacks
│   └── <service-name>/
│       ├── docker-compose.yml
│       ├── .env.example     # ALL required variables with placeholder values
│       └── README.md        # Setup instructions, access URL, notes
├── terraform/               # Infrastructure as Code
│   ├── homelab/             # ScaleComputing HyperCore VM workspace
│   ├── arcane/              # Arcane Git syncs and environment variables
│   ├── portainer/           # Retained Portainer configuration and state for rollback
│   ├── modules/             # Reusable Terraform modules
│   │   ├── cloud-images/    # Ubuntu LTS cloud image management
│   │   ├── portainer-stack/ # Portainer GitOps stack module (used by terraform/portainer)
│   │   ├── proxmox-vm/      # Proxmox VM module
│   │   ├── vm/              # ScaleComputing VM module
│   │   └── vm-cluster/      # Multi-VM cluster module
│   └── templates/           # New workspace starter templates
├── .github/
│   ├── workflows/           # yaml-lint, terraform-check, mermaid-check, changelog
│   ├── scripts/             # update-changelog.py, update-plex.sh, check-mermaid.mjs
│   ├── copilot-instructions.md
│   ├── skills/              # Copilot Agent Skills (kept minimal)
│   ├── agents/              # Custom agents; unifi-config-reviewer is a WIP owned by the user — never delete
│   └── instructions/        # Copilot instruction files (applyTo patterns)
├── docs/
│   ├── architecture.md      # Mermaid diagrams of deployed state
│   ├── adr/                 # Architecture decision records
│   └── resilience-planning.md  # Plan only; not deployed state
├── GLOSSARY.md              # Project vocabulary; use its terms
├── CODING_STANDARDS.md      # Rules the reviewer enforces
├── CHANGELOG.md             # Auto-updated by changelog.yml on every push to main
└── README.md
```

Deployed state lives in `terraform/` and `docker/`. Treat `docs/resilience-planning.md` as intent, never as evidence of what runs.

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Container orchestration | Docker Compose, Arcane GitOps |
| Reverse proxy / TLS | Traefik + Let's Encrypt (CloudNS DNS-01 challenge) |
| Container network | `proxynet` external Docker bridge network |
| Infrastructure (IaC) | Terraform — `ScaleComputing/hypercore` + `bpg/proxmox` providers |
| Automation scripts | Python 3, Bash |
| YAML validation | `yamllint` (config: `.github/.yamllint`) |
| Commit convention | Conventional Commits (enforced via commit hook) |

## Build & Run

**One-time prerequisite — create the shared network:**
```bash
docker network create proxynet
```

**Run a service manually for bootstrap or isolated testing:** Do not start a
second copy of an Arcane-managed project.
```bash
cd docker/<service-name>
cp .env.example .env
# Edit .env — fill in all placeholder values
docker compose up -d
```

**Validate YAML locally (matches CI):**
```bash
yamllint -c .github/.yamllint .
```

**Terraform workspace:** For first-time setup only, copy the example without
overwriting an existing `.envrc`.
```bash
cd terraform/homelab        # or terraform/arcane
cp .envrc.example .envrc    # only if .envrc does not already exist
direnv allow                # secrets come from Bitwarden: export BW_SESSION first
terraform init
terraform plan
terraform apply
```

Agents cannot unlock Bitwarden, so they cannot run `plan` or `apply`. Ask the user to run `direnv exec . terraform plan` and paste the output.

**Runtime access:** Ask the user for the SSH target. Use read-only commands by default (`docker logs`, `docker ps`, `docker inspect`). Run a host-changing command only after the user explicitly approves the specific operation and host; execute only that approved operation. Use `ssh.exe` or `scp.exe` when the user specifies them. Keep hostnames and usernames out of this public repo.

**Service removal:** After a reviewed apply, follow the read-only verification
checklist in `terraform/arcane/README.md`; report unavailable checks as pending.

## Testing

This is a configuration repo — validation replaces unit tests.

| Check | Command |
|-------|---------|
| YAML lint (all files) | `yamllint -c .github/.yamllint .` |
| Validate a compose file | `docker compose -f docker/<service>/docker-compose.yml config -q` (CI runs it; the local machine may lack `docker`) |
| Format Terraform | `terraform fmt -check -recursive terraform` |
| Validate Terraform | `cd terraform/<workspace> && terraform init -backend=false && terraform validate` |
| Preview infrastructure | `cd terraform/<workspace> && terraform plan` (user runs it) |
| Mermaid syntax | `npm i --no-save --no-package-lock mermaid@11 jsdom && git ls-files '*.md' \| xargs node .github/scripts/check-mermaid.mjs` (remove `node_modules` afterwards) |

If local Terraform is older than a workspace's `required_version`, check
`tfenv list` and use an installed compatible version with
`TFENV_TERRAFORM_VERSION=<version> terraform ...` for backend-free validation.
The user still runs plans and applies through direnv.

`.pre-commit-config.yaml` runs `yamllint` and `terraform fmt` locally; install with `pre-commit install`. CI checks live in `.github/workflows/`; read the workflow file for what a check enforces.

## Key Patterns and Conventions

### Standard Docker Service Pattern

Copy `docker/it-tools/docker-compose.yml`: pinned image, `container_name` matching the directory, `proxynet`, `${DOCKER_BASE_PATH}` volumes, and the five Traefik labels (`Host(`<name>.${TRAEFIK_BASE_DOMAIN}`)`, `websecure`, `certresolver=cloudns`).

### Exceptions to the Standard Pattern

| Service | Exception |
|---------|-----------|
| `plex` | `network_mode: host` — requires direct network for discovery |
| `netdata` | `network_mode: host` — direct system monitoring; no Traefik |
| `beszel` agent | `network_mode: host` + `/dev/dri` + `docker.sock` |
| `code-server` | `network_mode: service:code-server-ts` (Tailscale sidecar namespace) |
| `kasm` | Privileged, `/dev/dri`, host ports `3000` (setup) + `${KASM_PORT}` (runtime) |
| `iventoy` | Privileged, direct host ports (`26000`, `16000`, `10809`, `69/udp`), no Traefik |
| `home-assistant` | `proxynet` + `privileged: true` + `/run/dbus` |
| `gitea` | Adds `postgres:18` sidecar; SSH on `222:22` |
| `azerothcore` | Local build stack (`pull_policy: never`, image built on host); MySQL sidecar; host ports `3724` + `8085`, no Traefik |
| `storj-node` | Requires host port-forward `28967` (TCP + UDP) |
| `arcane` | Manually bootstrapped manager; its availability must not depend on its own Git sync |
| `portainer` | Stopped and retained for rollback; exposes `9443:9443` directly when restarted |
| `arcane-agent` | Manually bootstrapped remote agent; outbound only, no Traefik or Terraform stack |

### Common Environment Variables

| Variable | Purpose | Default |
|----------|---------|---------|
| `DOCKER_BASE_PATH` | Root path for all service data | `/docker` |
| `PUID` / `PGID` | File ownership (run `id` to find yours) | — |
| `TZ` | Timezone — always this value | `America/Los_Angeles` |
| `TRAEFIK_BASE_DOMAIN` | Base domain for all service URLs | e.g. `example.com` |

### Commit Convention

```
<type>(<scope>): <description>
```

Types: `feat` `fix` `docs` `style` `refactor` `perf` `test` `build` `ci` `chore` `revert`  
Scopes use the directory path: `docker/traefik`, `terraform/homelab`, `.github/workflows`  
Breaking changes: `feat!: drop TLS 1.0 support`

## CI/CD

Workflows in `.github/workflows/` validate pushes; `changelog.yml` appends to `CHANGELOG.md` on `main`.

**Arcane GitOps:** Terraform configures enabled Git syncs and their environment variables in `terraform/arcane`. Arcane polls Git and deploys projects locally on dh02 or through its dh01 agent. The manager and agent are bootstrapped independently of Git syncs. See `terraform/arcane/README.md` for deployment, secret handling, and recovery.

**Portainer rollback:** The manager and dh01 agent are stopped with restart disabled. Their containers, data, and `terraform/portainer` state and configuration are retained; do not remove them without an explicit decision.

**Dependabot:** Manually maintained in `.github/dependabot.yml`. Docker compose directories are matched by the `/docker/*` glob, so new services need no entry, except stateful images (databases, search indexes): add a `semver-major` ignore for each, since a major bump migrates the data directory. `compose-check.yml` fails when one is missing.

## Adding a New Docker Service

Create these 3 files together, then configure the Arcane Git sync:

1. **`docker/<service-name>/docker-compose.yml`** — use the standard pattern above
2. **`docker/<service-name>/.env.example`** — list every `${VAR}` referenced in the compose file with a descriptive placeholder value
3. **`docker/<service-name>/README.md`** — document: purpose, access URL (`https://<service>.<domain>`), prerequisites, notes

4. **`terraform/arcane/main.tf` and `variables.tf`** — follow an existing `arcane_gitops_sync` example. Add a default-off enable flag, target the intended environment (`"0"` for dh02 or the enrolled dh01 environment ID), and configure the repository, Compose path, project name, sync settings, and non-secret environment variables. Add any required inputs to `variables.tf` and `.envrc.example`.
5. **Secrets** — mark Terraform inputs sensitive and follow the existing environment-scoped `arcane_global_variable` examples: use `value_wo`, `value_wo_version`, `is_secret = true`, and `inject_into_containers = false`, and make the Git sync depend on its secrets. Never put secrets in `arcane_gitops_sync.environment_variables`, which is stored in Terraform state. Global variables are scoped to environments, not projects, and Arcane writes decrypted values to project files; restrict host access. Increment `value_wo_version` on secret changes.
6. **Deployment** — have the user review a Terraform plan before enabling and applying the sync; verify the project and service afterwards. Environment-only changes require a project redeploy. A no-change plan does not verify write-only secret values. Follow the service's migration instructions before transferring ownership of an existing project.

**YAML check:** Run `yamllint -c .github/.yamllint docker/<service-name>/docker-compose.yml` before committing.  
**Commit message:** `feat(docker/<service-name>): add initial <Service Name> stack`

### Change Cascade

| When you change... | Also update... |
|--------------------|----------------|
| `docker-compose.yml` environment vars | `.env.example` (add/remove vars) |
| Service internal port | Traefik `loadbalancer.server.port` label |
| Service name / container_name | Volume paths, Traefik labels, README access URL |
| `.env.example` variable added/renamed | `docker-compose.yml`, `README.md`, Arcane sync variables or scoped secrets, and related Terraform inputs and `.envrc.example` |
| Terraform module interface | All workspaces that call the module (`homelab/`, `portainer/`, `test/`) |

## Common Pitfalls

- **`proxynet` network missing** — `docker network create proxynet` must run before first deploy
- **`latest` image tag** — always pin; Dependabot can't track `latest`
- **Missing `.env.example`** — users need this to configure the stack
- **Hardcoded domain in Traefik label** — must be `` Host(`<name>.${TRAEFIK_BASE_DOMAIN}`) ``
- **GPU services without `/dev/dri`** — HandBrake, Webtop, Kasm, Ollama all need device mount
- **Port conflicts** — use Traefik routing; only add host ports for services that genuinely need them (PXE, P2P, etc.)

## Agent skills

### Issue tracker

Issues are tracked in GitHub Issues (`gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Default canonical labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context. See `docs/agents/domain.md`.

## Shared skills

Source: `@url:https://github.com/mattpocock/skills`.
In Hermes, call `skill_view` for matching work: `writing-for-agents` (agent docs), `codebase-design` (modules/interfaces), `domain-modeling` (domain models/ADRs), `pr` (PR bodies). No slash commands needed; profile skills update weekly.
