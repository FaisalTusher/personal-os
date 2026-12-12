#!/usr/bin/env python3
"""installer-requirements.py - which step of the installer wants which other step before it.

Reads every module.desc of the installer (Debian's and ours), prints the "requires" / "requiredModules" of those
that have any, and exits 1 when one of them still wants the step called "partition" (the sequence of
Personal OS has none: the page about drives and the step called personal-os-disk take its place).
With --report it only prints and exits 0.
"""
import glob
import re
import sys

import yaml

report = "--report" in sys.argv[1:]
wants, seen = [], []
for path in sorted(glob.glob("/usr/lib/*/calamares/modules/*/module.desc") + glob.glob("/usr/lib/calamares/modules/*/module.desc")):
    name = path.split("/")[-2]
    try:
        data = yaml.safe_load(open(path, encoding="utf-8")) or {}
    except yaml.YAMLError:
        # a descriptor that the YAML reader cannot read (the one of a step that this installer does not use,
        # such as mkinitfs, is like that): look at its text for what it requires instead
        text = open(path, encoding="utf-8", errors="replace").read()
        if re.search(r"^(requires|requiredModules):[^\n]*partition", text, re.M) or \
           re.search(r"^(requires|requiredModules):[ \t]*\n(?:[ \t]*-[^\n]*\n)*?[ \t]*-[ \t]*[\"']?partition", text, re.M):
            seen.append("%s (not YAML) wants partition" % name)
            wants.append(name)
        else:
            seen.append("%s (not YAML; it does not name the partition step)" % name)
        continue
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
