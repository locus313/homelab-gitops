import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

spec = importlib.util.spec_from_file_location("updater", Path(__file__).with_name("update-from-git.py"))
updater = importlib.util.module_from_spec(spec)
spec.loader.exec_module(updater)


class UpdaterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        for role, (path, service, image) in updater.ROLES.items():
            file = self.repo / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(yaml.safe_dump({"services": {service: {
                "container_name": service,
                "image": f"ghcr.io/getarcaneapp/{image}:v3.2.0",
            }}}))
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "-c", "user.name=Test", "-c",
             "user.email=test@example.com", "commit", "-qm", "pins"],
            check=True,
        )
        self.bootstrap = self.root / "bootstrap"
        self.bootstrap.mkdir()
        self.base = self.bootstrap / "docker-compose.yml"
        self.base.write_text((self.repo / updater.ROLES["manager"][0]).read_text().replace("v3.2.0", "v3.1.1"))
        (self.bootstrap / ".env").write_text("SECRET=not-real\n")
        self.image = "ghcr.io/getarcaneapp/manager:v3.1.1"
        self.service = "arcane"
        self.project = "arcane-bootstrap"
        self.watchtower_label = ""
        self.calls = []
        self.fail_deploy = False
        self.original_run = updater.run
        self.patches = [
            patch.object(updater, "REPOSITORY", str(self.repo)),
            patch.object(updater, "run", side_effect=self.run_command),
            patch.object(sys, "argv", ["update-from-git.py", "manager"]),
            patch.dict(os.environ, {
                "HOME": str(self.root), "ARCANE_COMPOSE_DIR": str(self.bootstrap),
                "ARCANE_COMPOSE_PROJECT": "arcane-bootstrap",
            }),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)

    def run_command(self, *args, **kwargs):
        if args[0] == "git":
            return self.original_run(*args, **kwargs)
        self.calls.append(args)
        if args[1] == "inspect":
            if "Config.Image" in args[3]:
                return SimpleNamespace(stdout=self.image + "\n")
            if "watchtower.enable" in args[3]:
                return SimpleNamespace(stdout=self.watchtower_label + "\n")
            if "Config.Labels" in args[3]:
                return SimpleNamespace(stdout=self.project + "\n")
            return SimpleNamespace(stdout="running healthy\n")
        if args[1] == "compose" and "up" in args:
            if self.fail_deploy:
                raise subprocess.CalledProcessError(1, args)
            self.image = yaml.safe_load(
                (self.bootstrap / "docker-compose.override.yml").read_text()
            )["services"][self.service]["image"]
            self.watchtower_label = "false"
        return SimpleNamespace(stdout="")

    def test_deploys_matching_pins_and_preserves_bootstrap(self):
        before = self.base.read_text()
        updater.main()
        self.assertEqual(self.image, "ghcr.io/getarcaneapp/manager:v3.2.0")
        self.assertEqual(self.base.read_text(), before)
        override = yaml.safe_load((self.bootstrap / "docker-compose.override.yml").read_text())
        self.assertEqual(override["services"]["arcane"]["labels"]["com.centurylinklabs.watchtower.enable"], "false")
        self.assertFalse((self.root / ".local/state/arcane-git-updater/manager/pending").exists())
        self.calls.clear()
        updater.main()
        self.assertFalse(any(call[1] in ("pull", "compose") for call in self.calls))

    def test_mismatched_pins_do_not_change_host(self):
        agent = self.repo / updater.ROLES["agent"][0]
        agent.write_text(agent.read_text().replace("v3.2.0", "v3.1.1"))
        subprocess.run(["git", "-C", str(self.repo), "add", "."], check=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "-c", "user.name=Test", "-c",
             "user.email=test@example.com", "commit", "-qm", "mismatch"],
            check=True,
        )
        with self.assertRaisesRegex(ValueError, "pins differ"):
            updater.main()
        self.assertFalse((self.bootstrap / "docker-compose.override.yml").exists())
        self.assertFalse(self.calls)

    def test_failed_deployment_blocks_retry_and_saves_previous_image(self):
        self.fail_deploy = True
        with self.assertRaises(subprocess.CalledProcessError):
            updater.main()
        state = self.root / ".local/state/arcane-git-updater/manager"
        previous = yaml.safe_load((state / "previous-override.yml").read_text())
        self.assertEqual(previous["services"]["arcane"]["image"], "ghcr.io/getarcaneapp/manager:v3.1.1")
        self.assertTrue((state / "pending").exists())
        self.calls.clear()
        with self.assertRaisesRegex(RuntimeError, "Previous deployment"):
            updater.main()
        self.assertFalse(self.calls)

    def test_unmanaged_override_is_never_overwritten(self):
        override = self.bootstrap / "docker-compose.override.yml"
        override.write_text("services: {}\n")
        with self.assertRaisesRegex(ValueError, "not managed"):
            updater.main()
        self.assertEqual(override.read_text(), "services: {}\n")

    def test_agent_deploys_from_its_own_pin(self):
        self.service = "arcane-agent"
        self.project = "arcane-agent"
        self.image = "ghcr.io/getarcaneapp/agent:v3.1.1"
        self.base.write_text((self.repo / updater.ROLES["agent"][0]).read_text().replace("v3.2.0", "v3.1.1"))
        with patch.object(sys, "argv", ["update-from-git.py", "agent"]), \
             patch.dict(os.environ, {"ARCANE_COMPOSE_PROJECT": self.project}):
            updater.main()
        self.assertEqual(self.image, "ghcr.io/getarcaneapp/agent:v3.2.0")


if __name__ == "__main__":
    unittest.main()
