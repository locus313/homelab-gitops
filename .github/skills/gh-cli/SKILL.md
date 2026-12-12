---
name: gh-cli
description: 'Use GitHub CLI for repositories, issues, pull requests, Actions, projects, releases, API requests, and other GitHub operations.'
---

# GitHub CLI

Use `gh <command> --help` for current flags. Consult only the reference needed
for the task; examples reflect gh 2.85.0 and may be outdated.

## References

- [Setup and authentication](./references/setup.md): installation, authentication, configuration, and browsing.
- [Repositories](./references/repositories.md): repository setup, cloning, forks, deploy keys, and settings.
- [Issues](./references/issues.md): issue creation, triage, editing, and lifecycle.
- [Pull requests](./references/pull-requests.md): creation, reviews, checks, merging, and branch updates.
- [Actions](./references/actions.md): workflows, runs, caches, secrets, and variables.
- [Other resources](./references/resources.md): projects, releases, gists, codespaces, organizations, search, labels, keys, extensions, and aliases.
- [API and advanced usage](./references/advanced.md): API and GraphQL, rulesets, attestations, output formatting, and common workflows.

## Gotchas

- Use existing authentication; do not print access tokens or secrets.
- For `gh pr edit` in this environment, use `env -u GH_TOKEN gh pr edit ...`
  if the injected token lacks `read:org`.
- Obtain explicit approval before destructive or privileged operations.
