"""Rules the recipe that publishes the image as a GitHub Release must keep.

Usage: python3 -I check-publish-workflow.py WORKFLOW.yml

Prints one line per broken rule, and nothing when every rule holds. The exit
status is 1 when a rule is broken, 0 when none is. It reads the file as text and
never runs anything from it. Needs PyYAML.

This recipe is the only one that may write to the repository (it makes a
release), so it is kept small: only a person with write access can start it, by
the button and by nothing else; it needs no secret but the token every run gets;
it uses no actions of other people; what a person types in reaches the script
only through environment variables; and it publishes the image of a build of
the build recipe that went green, never anything else. It makes a pre-release
unless the person who starts it unticks the box that comes ticked, and the
release has the number of the system inside the image.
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
need(
    isinstance(triggers, dict) and set(triggers) == {"workflow_dispatch"},
    "the recipe can be started by something other than the button (only workflow_dispatch is allowed)",
)
need(
    doc.get("permissions") == {"contents": "write", "actions": "read"},
    "permissions must be exactly 'contents: write' and 'actions: read'",
)
# the token every run gets is the only thing it may use
without_token = text.replace("secrets.GITHUB_TOKEN", "").replace("github.token", "")
need("secrets." not in without_token, "the recipe uses a secret other than the token of the run")

jobs = doc.get("jobs", {})
need(list(jobs) == ["publish"], "expected exactly one job, named publish")
job = jobs.get("publish", {})
need(
    isinstance(job.get("timeout-minutes"), int) and 0 < job["timeout-minutes"] <= 60,
    "the job needs a timeout of at most 60 minutes",
)
need(str(job.get("runs-on", "")).startswith("ubuntu-"), "runs-on must be a GitHub ubuntu runner")

inputs = ((triggers or {}).get("workflow_dispatch") or {}).get("inputs") or {}
need(set(inputs) == {"run_id", "tag", "prerelease"}, "the button must ask for exactly run_id, tag and prerelease")
box = inputs.get("prerelease") or {}
need(box.get("type") == "boolean" and box.get("default") is True,
     "the pre-release box must be a yes-no box that comes ticked (a pre-release unless a person unticks it)")

steps = job.get("steps", [])
need(len(steps) == 1, "expected exactly one step")
for step in steps:
    name = step.get("name", "(unnamed step)")
    action = step.get("uses")
    if action is not None:
        need(action.startswith("actions/"), f"step '{name}' uses an action not published by GitHub: {action}")
        need("@" in action, f"step '{name}' uses an action without a version: {action}")
    script = step.get("run")
    if script is not None:
        need("${{" not in script, f"step '{name}' puts an expression inside a script")
    env = step.get("env") or {}
    need("github.token" in str(env.get("GH_TOKEN", "")), "GH_TOKEN must be the token of the run")
    need("github.repository" in str(env.get("GH_REPO", "")),
         "GH_REPO must be the repository of the run: gh cannot tell which repository is meant, because the step holds no copy of the files")
    need("inputs.run_id" in str(env.get("RUN_ID", "")), "RUN_ID must come from the run_id input through env:")
    need("inputs.tag" in str(env.get("TAG", "")), "TAG must come from the tag input through env:")
    need("inputs.prerelease" in str(env.get("PRERELEASE", "")), "PRERELEASE must come from the prerelease input through env:")
    script = script or ""
    need("case $PRERELEASE in true|false) ;;" in script, "the box for the pre-release must be checked (true or false) before anything is done")
    need('if [ "$PRERELEASE" = true ]; then flags=--prerelease; fi' in script,
         "the release must be marked as a pre-release unless the box was unticked")
    need('--target "$sha" $flags ' in script, "the flags of the release must reach gh create")
    need("contents/image/settings.sh?ref=$sha" in script and "OS_VERSION" in script,
         "the version of the system must be read from image/settings.sh of the commit of the build")
    need('[ "$TAG" = "v$osv" ]' in script, "the release must be called v and the version of the system inside the image")
    # (a line of its own: the words also stand in the notes that tell the readers how to check their download)
    need("sha256sum -c SHA256SUMS" in [line.strip() for line in script.splitlines()],
         "the image must be checked against its SHA256SUMS before it is published")
    need(".github/workflows/build-iso.yml" in script, "only the image of a build of the build recipe may be published")
    need('"$conclusion" = success' in script, "only the image of a build that went green may be published")
    need("gh run download" in script, "the image must be fetched from the build")
    need("gh release create" in script, "the release is not made")

if problems:
    print("\n".join(problems))
    sys.exit(1)
