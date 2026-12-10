"""Rules the recipe that publishes a Personal OS update must keep.

Usage: python3 -I check-update-workflow.py WORKFLOW.yml

Prints one line per broken rule, and nothing when every rule holds. The exit
status is 1 when a rule is broken, 0 when none is. It reads the file as text and
never runs anything from it. Needs PyYAML.

This recipe holds the most dangerous secret of the project: whoever has the key
that signs updates can send programs to every computer that runs Personal OS. So
it is kept small and strict: only a person with write access can start it, by the
button and by nothing else, and only from the branch main; it uses one secret,
the signing key, in one step only, through an environment variable and never
through the text of a script; it uses only actions published by GitHub and
downloads nothing else; it runs as an ordinary user and never uses sudo; it runs
the tests of the programs that update a computer
before it publishes; and it signs and publishes by image/update/publish.sh, which
checks the key against the public key the images carry.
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
    isinstance(triggers, dict) and set(triggers) == {"workflow_dispatch"},
    "the recipe can be started by something other than the button (only workflow_dispatch is allowed)",
)
inputs = ((triggers or {}).get("workflow_dispatch") or {}).get("inputs") or {}
need(set(inputs) == {"version"}, "the button must ask for exactly version")
need(
    doc.get("permissions") == {"contents": "write"},
    "permissions must be exactly 'contents: write'",
)

# the one secret, used once, and the token every run gets
without_key = text.replace("secrets.UPDATE_SIGNING_KEY", "", 1)
need(text.count("secrets.UPDATE_SIGNING_KEY") == 1, "the signing key must be named exactly once")
need("secrets." not in without_key.replace("github.token", ""), "the recipe uses a secret other than UPDATE_SIGNING_KEY")

jobs = doc.get("jobs", {})
need(list(jobs) == ["publish"], "expected exactly one job, named publish")
job = jobs.get("publish", {})
need(
    isinstance(job.get("timeout-minutes"), int) and 0 < job["timeout-minutes"] <= 60,
    "the job needs a timeout of at most 60 minutes",
)
need(str(job.get("runs-on", "")).startswith("ubuntu-"), "runs-on must be a GitHub ubuntu runner")
need(
    str(job.get("if", "")).strip() == "github.ref == 'refs/heads/main'",
    "the job must run only from the branch main (if: github.ref == 'refs/heads/main')",
)

steps = job.get("steps", [])
need(len(steps) == 4, "expected exactly four steps: get the files, check the programs, build the package, sign and publish")

signing = [s for s in steps if "secrets.UPDATE_SIGNING_KEY" in str(s.get("env", ""))]
need(len(signing) == 1, "the signing key must be given to exactly one step")
for step in steps:
    name = step.get("name", "(unnamed step)")
    action = step.get("uses")
    if action is not None:
        need(action.startswith("actions/"), f"step '{name}' uses an action not published by GitHub: {action}")
        need("@" in action, f"step '{name}' uses an action without a version: {action}")
    script = step.get("run")
    if script is not None:
        need("${{" not in script, f"step '{name}' puts an expression inside a script")
        need(
            not re.search(r"\b(curl|wget|pip3?|npm|npx|apt-get|apt|gem|cargo)\b", script),
            f"step '{name}' downloads or installs something; the recipe may only run the project's own programs",
        )
        need(
            not re.search(r"\bset\s+-[A-Za-z]*x|\b(sh|bash)\s+-[A-Za-z]*x", script),
            f"step '{name}' prints every command, which could print a secret",
        )
        for line in script.splitlines():
            code = line.strip()
            if not code.startswith("#") and re.search(r"\bsudo\b", code):
                need(False, f"step '{name}' uses sudo; the recipe runs as an ordinary user and needs no more rights")
    env = step.get("env") or {}
    for value in env.values():
        if "${{" in str(value):
            need(
                re.fullmatch(r"\$\{\{ (inputs\.version|secrets\.UPDATE_SIGNING_KEY|github\.token) \}\}", str(value)) is not None,
                f"step '{name}' passes something other than the version, the signing key or the token through env: {value}",
            )

if len(signing) == 1:
    step = signing[0]
    script = step.get("run", "")
    env = step.get("env") or {}
    need("secrets.UPDATE_SIGNING_KEY" in str(env.get("UPDATE_SIGNING_KEY", "")), "UPDATE_SIGNING_KEY must be the secret of that name")
    need("github.token" in str(env.get("GH_TOKEN", "")), "GH_TOKEN must be the token of the run")
    need("sh image/update/publish.sh" in script, "the signing step must run image/update/publish.sh")
    need(
        "--public-key image/update/personal-os-archive.asc" in script,
        "the key must be checked against image/update/personal-os-archive.asc, the public key the images carry",
    )
    need('--repo "$GITHUB_REPOSITORY"' in script, "the update must be published to this repository")
    need(
        not re.search(r"\b(echo|printf|cat)\b[^\n]*UPDATE_SIGNING_KEY", script),
        "the signing step must not print the key",
    )
    need(steps and steps[-1] is step, "the signing step must be the last one")

checks = [s for s in steps if "image/update/tests/package-tests.sh" in str(s.get("run", ""))]
need(len(checks) == 1, "one step must run the tests of the package")
if len(checks) == 1:
    script = checks[0]["run"]
    for test in ("image/update/tests/publish-tests.sh", "launcher/tests/update-tests.sh"):
        need(f"sh {test}" in script, f"the checks before publishing must run {test}")
    need("set -eu" in script, "the checks before publishing must stop at the first failure (set -eu)")
    if len(signing) == 1:
        need(steps.index(checks[0]) < steps.index(signing[0]), "the tests must run before the signing step")

build = [s for s in steps if "image/build.sh --stage-only" in str(s.get("run", ""))]
need(len(build) == 1, "one step must build the package with image/build.sh --stage-only")
if len(build) == 1:
    script = build[0]["run"]
    env = build[0].get("env") or {}
    need("inputs.version" in str(env.get("VERSION", "")), "VERSION must come from the version input through env:")
    need('[ "$VERSION" = "$OS_VERSION" ]' in script, "the version typed must be compared with OS_VERSION in image/settings.sh")
    need("UPDATE_URL" in script, "the address that the images look at must be checked against this repository")
    need("[ -s image/update/personal-os-archive.asc ]" in script, "the build must stop when the public key is missing")

checkouts = [s for s in steps if str(s.get("uses", "")).startswith("actions/checkout")]
need(len(checkouts) == 1, "expected exactly one checkout")
for step in checkouts:
    need((step.get("with") or {}).get("persist-credentials") is False, "the checkout must not keep the token (persist-credentials: false)")

if problems:
    print("\n".join(problems))
    sys.exit(1)
