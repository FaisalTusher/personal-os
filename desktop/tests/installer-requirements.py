#!/usr/bin/env python3
"""installer-requirements.py - which step of the installer wants which other step before it.

Reads every module.desc of the installer (Debian's and ours), prints the "requires" / "requiredModules" of those
that have any, and exits 1 when one of them still wants the step called "partition" (the sequence of
Personal OS has none: the page about drives and the step called personal-os-disk take its place).
With --report it only prints and exits 0.
"""
import glob
import sys

import yaml

report = "--report" in sys.argv[1:]
wants, seen = [], []
for path in sorted(glob.glob("/usr/lib/*/calamares/modules/*/module.desc") + glob.glob("/usr/lib/calamares/modules/*/module.desc")):
    try:
        data = yaml.safe_load(open(path, encoding="utf-8")) or {}
    except yaml.YAMLError as problem:
        print("cannot read %s: %s" % (path, str(problem).splitlines()[0]))
        wants.append(path)
        continue
    name = path.split("/")[-2]
    for key in ("requires", "requiredModules"):
        value = data.get(key)
        if value:
            seen.append("%s %s=%s" % (name, key, value))
            if "partition" in (value if isinstance(value, list) else [value]):
                wants.append(name)
print("; ".join(seen) if seen else "no step lists another step that it requires")
if wants:
    print("these still want the partition step before them: " + " ".join(wants))
sys.exit(0 if report or not wants else 1)
