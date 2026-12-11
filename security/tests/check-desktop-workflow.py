"""Rules the recipe "Desktop check" must keep.

Usage: python3 -I check-desktop-workflow.py WORKFLOW.yml

Prints one line per broken rule, and nothing when every rule holds. The exit
status is 1 when a rule is broken, 0 when none is. It reads the file as text and
never runs anything from it. Needs PyYAML.

The recipe looks at the desktop, the web browser and Wine inside a Debian 13
container, in minutes instead of the long image build, and keeps what it finds
(text and pictures). It is a throw-away tool, so it is kept small and strict: only
someone who may change the repository can start it, by the button or by pushing to
the one branch "desktop-check"; it can only read the repository; it uses no secret
and no expression inside a script; it uses only actions published by GitHub; every
job runs inside the Debian 13 container "debian:trixie" without extra rights (no
--privileged, no host network, no host process space, no Docker socket), shares only
the checked-out files, and uploads only what it wrote to the folder out/.
"""

import re
import sys

import yaml

path = sys.argv[1]
with open(path, encoding="utf-8") as fh:
    text = fh.read()
doc = yaml.safe_load(text)

problems = []


def need(condition, message):
    if not condition:
        problems.append(message)


# PyYAML reads the key "on" as the boolean True (a YAML 1.1 quirk).
triggers = doc.get("on", doc.get(True))
need(
    isinstance(triggers, dict) and set(triggers) == {"workflow_dispatch", "push"},
    "the recipe can be started by something other than the button or a push (only workflow_dispatch and push are allowed)",
)
push = (triggers or {}).get("push")
need(
    isinstance(push, dict) and set(push) == {"branches"} and push.get("branches") == ["desktop-check"],
    "a push may start it only on the branch desktop-check (no other branch, no tags, no paths)",
)
need(
    ((triggers or {}).get("workflow_dispatch") or {}) == {},
    "the button must ask for nothing (no inputs: nothing typed may reach a script)",
)
need(doc.get("permissions") == {"contents": "read"}, "permissions must be exactly 'contents: read'")
need("secrets." not in text, "the recipe uses secrets")
need("github.token" not in text and "GITHUB_TOKEN" not in text, "the recipe uses the token of the run")

jobs = doc.get("jobs", {})
need(bool(jobs), "no jobs")
for name, job in jobs.items():
    where = f"job {name}"
    need(
        isinstance(job.get("timeout-minutes"), int) and 0 < job["timeout-minutes"] <= 60,
        f"{where} needs a timeout of at most 60 minutes",
    )
    need(str(job.get("runs-on", "")).startswith("ubuntu-"), f"{where}: runs-on must be a GitHub ubuntu runner")
    need("permissions" not in job, f"{where} must not change the permissions of the recipe")
    need("environment" not in job and "container" not in job and "services" not in job, f"{where} uses an environment, a container or services of the job")
    steps = job.get("steps", [])
    need(len(steps) >= 2, f"{where}: expected at least the checkout and one more step")
    for step in steps:
        label = step.get("name", "(unnamed step)")
        action = step.get("uses")
        if action is not None:
            need(action.startswith("actions/"), f"{where}, step '{label}' uses an action not published by GitHub: {action}")
            need("@" in action, f"{where}, step '{label}' uses an action without a version: {action}")
            if action.startswith("actions/checkout"):
                need(
                    str((step.get("with") or {}).get("persist-credentials")).lower() == "false",
                    f"{where}, step '{label}': the checkout must not keep the token (persist-credentials: false)",
                )
            if action.startswith("actions/upload-artifact"):
                upload = str((step.get("with") or {}).get("path", ""))
                need(
                    all(line.strip().startswith("out/") for line in upload.splitlines() if line.strip()),
                    f"{where}, step '{label}' uploads something that is not in the folder out/",
                )
        for value in (step.get("env") or {}).values():
            need("${{" not in str(value), f"{where}, step '{label}' passes an expression through env: {value}")
        script = step.get("run")
        if script is not None:
            need("${{" not in script, f"{where}, step '{label}' puts an expression inside a script")
            need(not re.search(r"\bsudo\b", script), f"{where}, step '{label}' uses sudo")
            need(
                not re.search(r"\b(curl|wget|pip3?|npm|npx|gem|cargo)\b", script),
                f"{where}, step '{label}' downloads or installs something on the runner itself",
            )
            need(
                not re.search(r"--privileged|--network[ =]+host|--net[ =]+host|--pid[ =]+host|--ipc[ =]+host|--cap-add|--device|docker\.sock|--security-opt|--userns",
                              script),
                f"{where}, step '{label}' gives the container more rights than a plain one",
            )
            need(not re.search(r"\bdocker\s+(login|push|build|commit|save)\b", script), f"{where}, step '{label}' uses docker for something other than running a throw-away container")
            for run in re.findall(r"docker run\b(.*?)(?:\n\s*sh -ec|\n\s*' )", script, re.S):
                need("debian:trixie" in run, f"{where}, step '{label}': the container must be debian:trixie")
                volumes = re.findall(r"--volume\s+(\S+)", run)
                need(
                    volumes == ['"$GITHUB_WORKSPACE:/work"'],
                    f"{where}, step '{label}': the only thing shared with the container is the checked-out project ($GITHUB_WORKSPACE:/work)",
                )
            images = re.findall(r"^\s*([A-Za-z0-9._/-]+:[A-Za-z0-9._-]+)\s*\\?$", script, re.M)
            for image in images:
                need(image == "debian:trixie", f"{where}, step '{label}' runs an image other than debian:trixie: {image}")
            need(not re.search(r"\bset\s+-[A-Za-z]*x", script), f"{where}, step '{label}' prints every command")

for line in problems:
    print(line)
sys.exit(1 if problems else 0)
