# Ansible Linux Setup Lab

Review a small Linux setup baseline before writing a deployment. The included snapshot describes a fictional host: `jq` is absent, its mock agent is running but not enabled at boot, one directory is too permissive, and the log directory is missing.

## Run the offline check

Python 3.10+; no dependencies or live inventory.

```sh
python -B setup_plan.py profile.example.json snapshot.example.json
python -B setup_plan.py profile.example.json snapshot.example.json --check
python -B -m unittest -v
```

The example reports **four mismatches** across six checks. Ordinary plan mode exits 0 even when it finds differences. With `--check`, exit 1 means drift; exit 2 means invalid input or a file read failure. An unlisted package is left alone. A missing service is shown as `null`, not assumed disabled or stopped.

## Optional: run the assertions in Ansible

If you already have `ansible-playbook`, use a disposable local VM/container and a temporary directory. The generated play uses only [Ansible's assert module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/assert_module.html) with embedded fixture results. No service management, privilege escalation, remote inventory, package install, or directory creation takes place.

```sh
demo_dir=$(mktemp -d)
python -B setup_plan.py profile.example.json snapshot.example.json --format playbook > "$demo_dir/setup-check.json"
ansible-playbook -i localhost, --syntax-check "$demo_dir/setup-check.json"
ansible-playbook -i localhost, "$demo_dir/setup-check.json"
rm -f "$demo_dir/setup-check.json"
rmdir "$demo_dir"
```

The example is meant to fail its assertion run because four values differ. The Python CLI and generated playbook structure are verified by the local tests; Ansible runtime was not available in the build environment.

## Exercise

Copy `snapshot.example.json` to a scratch file. Add `jq`; enable the mock agent but leave it running; change both directory modes to `0750` (adding the missing directory to the fixture). Run with `--check` and confirm zero mismatches. Now mark the agent stopped: the report should show one mismatch with `running`, separate from `enabled`.

This is a planning and assertion model, not a live host audit, deployment, security certification, or replacement for verifying a real machine.
