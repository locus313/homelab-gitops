#!/usr/bin/env python3
"""Apply matching Arcane image pins from Git without depending on Arcane."""

import fcntl
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

REPOSITORY = "https://github.com/locus313/homelab-gitops.git"
MARKER = "# Managed by arcane-git-updater; do not edit.\n"
ROLES = {
    "manager": ("docker/arcane/docker-compose.yml", "arcane", "manager"),
    "agent": ("docker/arcane-agent/docker-compose.yml", "arcane-agent", "agent"),
}


def run(*args, **kwargs):
    return subprocess.run(args, check=True, text=True, **kwargs)


def image_pin(compose, service, image):
    data = yaml.safe_load(compose)
    pin = data["services"][service]["image"]
    match = re.fullmatch(rf"ghcr\.io/getarcaneapp/{image}:(v\d+\.\d+\.\d+)", pin)
    if not match:
        raise ValueError(f"Invalid {image} image pin")
    return pin, match.group(1)


def fetch_pins():
    with tempfile.TemporaryDirectory(prefix="arcane-git-updater-") as directory:
        run("git", "init", "--quiet", directory)
        run("git", "-C", directory, "fetch", "--quiet", "--depth=1", REPOSITORY, "refs/heads/main")
        pins = {}
        for role, (path, service, image) in ROLES.items():
            contents = run(
                "git", "-C", directory, "show", f"FETCH_HEAD:{path}", capture_output=True
            ).stdout
            pins[role] = image_pin(contents, service, image)
        if pins["manager"][1] != pins["agent"][1]:
            raise ValueError("Manager and agent pins differ; refusing to deploy")
        return pins


def write_atomic(path, text):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def health(container, role, env):
    for _ in range(60):
        state = run(
            "docker", "inspect", "--format",
            "{{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}",
            container, capture_output=True, env=env,
        ).stdout.strip()
        if state == "running healthy" or (role == "agent" and state == "running none"):
            return
        time.sleep(2)
    raise RuntimeError(f"{container} did not become healthy; manual recovery required")


def override_contents(service, image):
    return MARKER + yaml.safe_dump(
        {"services": {service: {
            "image": image,
            "labels": {"com.centurylinklabs.watchtower.enable": "false"},
        }}},
        sort_keys=False,
    )


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ROLES:
        raise ValueError("Usage: update-from-git.py manager|agent")
    role = sys.argv[1]
    _, service, _ = ROLES[role]
    directory = Path(os.environ["ARCANE_COMPOSE_DIR"])
    project = os.environ["ARCANE_COMPOSE_PROJECT"]
    if not directory.is_absolute() or not project:
        raise ValueError("Set ARCANE_COMPOSE_DIR to an absolute path and ARCANE_COMPOSE_PROJECT")
    base = directory / "docker-compose.yml"
    dotenv = directory / ".env"
    override = directory / "docker-compose.override.yml"
    if not base.is_file() or not dotenv.is_file():
        raise ValueError("Bootstrap Compose file or .env is missing")

    state = Path.home() / ".local" / "state" / "arcane-git-updater" / role
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (state / "lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        pending = state / "pending"
        if pending.exists():
            raise RuntimeError(f"Previous deployment was interrupted or failed; inspect {pending}")
        for name in ("docker-compose.override.yaml", "compose.override.yml", "compose.override.yaml"):
            if os.path.lexists(directory / name):
                raise ValueError(f"Conflicting Compose override exists: {name}")
        if override.is_symlink():
            raise ValueError("Compose override must not be a symlink")
        if override.exists() and not override.read_text().startswith(MARKER):
            raise ValueError("Existing Compose override is not managed by this updater")

        pins = fetch_pins()
        desired = pins[role][0]
        base_data = yaml.safe_load(base.read_text())
        if set(base_data["services"]) != {service} or base_data["services"][service].get("container_name") != service:
            raise ValueError("Bootstrap Compose must contain only the expected named container")
        image_pin(base.read_text(), service, ROLES[role][2])
        env = {"HOME": str(Path.home()), "PATH": os.defpath}
        current = run(
            "docker", "inspect", "--format", "{{.Config.Image}}", service,
            capture_output=True, env=env,
        ).stdout.strip()
        current_project = run(
            "docker", "inspect", "--format", '{{index .Config.Labels "com.docker.compose.project"}}',
            service, capture_output=True, env=env,
        ).stdout.strip()
        if current_project != project:
            raise ValueError("Configured Compose project does not match the running container")
        image_pin(yaml.safe_dump({"services": {service: {"image": current}}}), service, ROLES[role][2])
        contents = override_contents(service, desired)
        watchtower = run(
            "docker", "inspect", "--format",
            '{{index .Config.Labels "com.centurylinklabs.watchtower.enable"}}',
            service, capture_output=True, env=env,
        ).stdout.strip()
        if override.exists() and override.read_text() == contents and current == desired and watchtower == "false":
            health(service, role, env)
            print(f"{service} already uses {desired}")
            return

        compose = (
            "docker", "compose", "--project-directory", str(directory), "--env-file", str(dotenv),
            "--project-name", project, "-f", str(base),
        )
        with tempfile.NamedTemporaryFile(mode="w", dir=directory) as candidate:
            candidate.write(contents)
            candidate.flush()
            run(*compose, "-f", candidate.name, "config", "-q", env=env)
        run("docker", "pull", desired, env=env)
        write_atomic(state / "previous-override.yml", override_contents(service, current))
        write_atomic(pending, f"{desired}\n")
        write_atomic(override, contents)
        run(*compose, "-f", str(override), "up", "-d", "--no-deps", service, env=env)
        health(service, role, env)
        actual = run(
            "docker", "inspect", "--format", "{{.Config.Image}}", service,
            capture_output=True, env=env,
        ).stdout.strip()
        if actual != desired:
            raise RuntimeError(f"{service} is running an unexpected image; manual recovery required")
        pending.unlink()
        print(f"{service} deployed {desired}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.SubprocessError, yaml.YAMLError) as error:
        print(f"arcane-git-updater: {error}", file=sys.stderr)
        sys.exit(1)
