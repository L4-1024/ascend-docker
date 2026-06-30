#!/usr/bin/env python3
"""Patch a requirements.txt file by commenting out or replacing pinned packages.

Usage:
    python patch_requirements.py <requirements_file> <action>...

Actions:
    skip <package>          Comment out the package line (prefix with '# skipped: ')
    replace <package> <new> Replace the package line with <new>

Each action reports whether the target was found. Non-zero exit if any action
fails to find its target package (upstream may have changed).
"""
import sys
import re


def apply_patches(requirements_path, actions):
    with open(requirements_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    missing = []
    for action in actions:
        if action[0] == "skip":
            package = action[1]
            pattern = re.compile(rf"^{re.escape(package)}\b")
            found = False
            for i, line in enumerate(lines):
                if pattern.match(line.strip()):
                    lines[i] = f"# skipped for cp313 base image: {line.rstrip()}\n"
                    found = True
                    break
            if not found:
                missing.append(f"skip {package}")
        elif action[0] == "replace":
            package = action[1]
            replacement = action[2]
            pattern = re.compile(rf"^{re.escape(package)}\b")
            found = False
            for i, line in enumerate(lines):
                if pattern.match(line.strip()):
                    lines[i] = f"{replacement}\n"
                    found = True
                    break
            if not found:
                missing.append(f"replace {package} -> {replacement}")

    with open(requirements_path, "w", encoding="utf-8") as f:
        f.writelines(lines)

    if missing:
        print(f"WARN: patches not applied (upstream may have changed): {missing}", file=sys.stderr)
        return 1
    return 0


def main():
    if len(sys.argv) < 3:
        print(__doc__, file=sys.stderr)
        sys.exit(2)

    requirements_path = sys.argv[1]
    actions = []
    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "skip" and i + 1 < len(sys.argv):
            actions.append(("skip", sys.argv[i + 1]))
            i += 2
        elif sys.argv[i] == "replace" and i + 2 < len(sys.argv):
            actions.append(("replace", sys.argv[i + 1], sys.argv[i + 2]))
            i += 3
        else:
            print(f"Unknown action: {sys.argv[i]}", file=sys.stderr)
            sys.exit(2)

    sys.exit(apply_patches(requirements_path, actions))


if __name__ == "__main__":
    main()
