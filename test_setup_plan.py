import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent
CLI = ROOT / "setup_plan.py"
PROFILE = ROOT / "profile.example.json"
SNAPSHOT = ROOT / "snapshot.example.json"


class SetupPlanCLI(unittest.TestCase):
    def run_cli(self, *options, profile=PROFILE, snapshot=SNAPSHOT):
        return subprocess.run(
            [sys.executable, "-B", str(CLI), str(profile), str(snapshot), *options],
            text=True, capture_output=True, timeout=5,
        )

    def mock(self, data):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "fixture.json"
        path.write_text(json.dumps(data) if not isinstance(data, str) else data)
        return path

    def profile(self):
        return json.loads(PROFILE.read_text())

    def test_demo_counts(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0)
        plan = json.loads(result.stdout)
        self.assertEqual(plan["changes_needed"], 4)
        self.assertEqual(len(plan["checks"]), 6)

    def test_checks_do_not_require_removing_extra_packages(self):
        result = self.run_cli()
        checks = json.loads(result.stdout)["checks"]
        self.assertNotIn("unrelated-package", {item["name"] for item in checks})

    def test_check_exit_reports_drift(self):
        result = self.run_cli("--check")
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stdout.strip())
        self.assertEqual(result.stderr, "")

    def test_converged_check(self):
        result = self.run_cli("--check", snapshot=PROFILE)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["changes_needed"], 0)

    def test_absent_false_service_still_drifts(self):
        profile = {"packages": [], "services": {"lab-agent": {"enabled": False, "running": False}}, "directories": {}}
        snapshot = {"packages": [], "services": {}, "directories": {}}
        result = self.run_cli("--check", profile=self.mock(profile), snapshot=self.mock(snapshot))
        plan = json.loads(result.stdout)
        self.assertEqual(plan["changes_needed"], 2)
        self.assertTrue(all(row["observed"] is None for row in plan["checks"]))

    def test_generated_playbook_is_read_only_local(self):
        result = self.run_cli("--format", "playbook")
        self.assertEqual(result.returncode, 0)
        [play] = json.loads(result.stdout)
        self.assertEqual(play["hosts"], "localhost")
        self.assertEqual(play["connection"], "local")
        self.assertIs(play["gather_facts"], False)
        self.assertIs(play["become"], False)
        [task] = play["tasks"]
        self.assertEqual(set(task), {"name", "ansible.builtin.assert", "loop", "loop_control"})
        self.assertEqual(task["ansible.builtin.assert"]["that"], ["setup_item.compliant"])
        self.assertEqual(sum(not item["compliant"] for item in task["loop"]), 4)

    def test_display_order_is_stable(self):
        profile = self.profile()
        profile["packages"].reverse()
        result = self.run_cli(profile=self.mock(profile))
        self.assertEqual(result.stdout, self.run_cli().stdout)

    def test_rejects_injection_and_traversal(self):
        for name in ("{{ test }}", "weird\nname"):
            profile = self.profile()
            profile["packages"] = [name]
            with self.subTest(name=name):
                self.assertEqual(self.run_cli(profile=self.mock(profile)).returncode, 2)
        profile = self.profile()
        profile["directories"] = {"/etc/../unsafe": "0750"}
        self.assertEqual(self.run_cli(profile=self.mock(profile)).returncode, 2)

    def test_rejects_malformed_services_and_modes(self):
        profile = self.profile()
        profile["services"]["lab-agent"]["enabled"] = 1
        self.assertEqual(self.run_cli(profile=self.mock(profile)).returncode, 2)
        profile = self.profile()
        profile["directories"]["/var/log/lab-agent"] = 750
        self.assertEqual(self.run_cli(profile=self.mock(profile)).returncode, 2)

    def test_rejects_duplicates_and_empty_profile(self):
        self.assertEqual(self.run_cli(profile=self.mock('{"packages":[],"packages":[],"services":{},"directories":{}}')).returncode, 2)
        result = self.run_cli(profile=self.mock({"packages": [], "services": {}, "directories": {}}))
        self.assertEqual(result.returncode, 2)
        self.assertIn("at least one requirement", result.stderr)

    def test_inputs_are_not_changed(self):
        profile = self.mock(self.profile())
        before = profile.read_bytes()
        self.assertEqual(self.run_cli(profile=profile, snapshot=profile).returncode, 0)
        self.assertEqual(profile.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
