---
applyTo: '**/Dockerfile,**/Dockerfile.*,**/*.dockerfile,**/docker-compose*.yml,**/docker-compose*.yaml,**/compose*.yml,**/compose*.yaml'
description: 'Project-specific Docker and Compose constraints for homelab-gitops.'
---

# Container guidance

Read `AGENTS.md` and `CODING_STANDARDS.md`; they are authoritative.

- Pin every image to a specific version; `:latest` is forbidden.
- Compose host paths use `${DOCKER_BASE_PATH}`, domains use `${TRAEFIK_BASE_DOMAIN}`, and `TZ` is `America/Los_Angeles`.
- Route service traffic through Traefik and the external `proxynet` network unless `AGENTS.md` documents an exception.
- Keep required variables in each service's `.env.example`; keep secrets out of tracked files.
- Follow the existing `docker/<service>/` structure and update the service README when its contract changes.
- Run the static validation from `.github/workflows/compose-check.yml`; do not start services or change hosts as part of validation.
