"""Rules the cloud-build recipe must keep.

Usage: python3 -I check-workflow.py WORKFLOW.yml

Prints one line per broken rule, and nothing when every rule holds. The exit
status is 1 when a rule is broken, 0 when none is. It reads the file as text and
never runs anything from it. Needs PyYAML.

The recipe builds the operating system, so a careless change to it could let
someone else's code run with access to the build. These rules keep it small:
only someone with write access can start it (the button, or a push to the one
branch "build-iso"), it can only read the repository, it uses no secrets,
it uses only actions published by GitHub, and what a person types in reaches the
build through an environment variable, never through the text of a script.
"""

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
started_ok = (
    isinstance(triggers, dict)
    and "workflow_dispatch" in triggers
    and set(triggers) <= {"workflow_dispatch", "push"}
    and ("push" not in triggers or triggers["push"] == {"branches": ["build-iso"]})
)
need(
    started_ok,
    "the recipe can be started by something other than a person with write access "
    "(only workflow_dispatch, and a push to the branch build-iso, are allowed)",
)
need(
    doc.get("permissions") == {"contents": "read"},
    "permissions must be exactly 'contents: read'",
)
need("secrets." not in text, "the recipe uses secrets")

jobs = doc.get("jobs", {})
need(list(jobs) == ["build"], "expected exactly one job, named build")
job = jobs.get("build", {})
need(
    isinstance(job.get("timeout-minutes"), int) and 0 < job["timeout-minutes"] <= 360,
    "the job needs a timeout of at most 360 minutes",
)
need(str(job.get("runs-on", "")).startswith("ubuntu-"), "runs-on must be a GitHub ubuntu runner")

steps = job.get("steps", [])
for step in steps:
    name = step.get("name", "(unnamed step)")
    action = step.get("uses")
    if action is not None:
        need(action.startswith("actions/"), f"step '{name}' uses an action not published by GitHub: {action}")
        need("@" in action, f"step '{name}' uses an action without a version: {action}")
    script = step.get("run")
    if script is not None:
        need("${{" not in script, f"step '{name}' puts an expression inside a script")

build = [s for s in steps if "debian:trixie" in str(s.get("run", ""))]
need(len(build) == 1, "exactly one step must build inside debian:trixie")
if len(build) == 1:
    script = build[0]["run"]
    env = build[0].get("env") or {}
    need("--privileged" in script, "the build container must run with --privileged (live-build needs it)")
    need("sh image/build.sh" in script, "the build step must run sh image/build.sh")
    need(
        "--env EXTRA_PACKAGES" in script and "--env WITH_BROWSER" in script,
        "the inputs must be passed to the container as --env variables",
    )
    need(
        "inputs.extra_packages" in str(env.get("EXTRA_PACKAGES", "")),
        "EXTRA_PACKAGES must come from the extra_packages input through env:",
    )
    need(
        "inputs.with_browser" in str(env.get("WITH_BROWSER", "")),
        "WITH_BROWSER must come from the with_browser input through env:",
    )

uploads = [s for s in steps if str(s.get("uses", "")).startswith("actions/upload-artifact")]
paths = " ".join(str((s.get("with") or {}).get("path", "")) for s in uploads)
need("dist/*.iso" in paths, "the finished ISO is not uploaded")
need("dist/SHA256SUMS" in paths, "the checksum file is not uploaded")

if problems:
    print("\n".join(problems))
    sys.exit(1)
