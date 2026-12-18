"""Compare installed @deepseek-ai packages with the upstream tag's source tree (M3.4 provenance).

Usage: python3 -I -B npm_vs_tag.py INSTALLED_ROOT TAG_SOURCE_ROOT

Reads files only and never imports or runs package code. For every @deepseek-ai package found under
INSTALLED_ROOT (npm's node_modules or extracted tarballs), each file under src/ and its bundle patch
must match the package of the same name in TAG_SOURCE_ROOT byte for byte. The built lib/ is not
compared: that needs a rebuild. Prints one JSON summary and exits 1 on any difference. Packages that
the tag does not contain are listed under not_in_tag for a separate check.
"""
import json
import os
import sys

SCOPE = "@deepseek-ai/"


def find_packages(root):
    found = {}
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d != ".git" and not os.path.islink(os.path.join(base, d)))
        if "package.json" not in files:
            continue
        try:
            with open(os.path.join(base, "package.json"), encoding="utf-8") as handle:
                meta = json.load(handle)
        except (OSError, ValueError):
            continue
        name = meta.get("name") if isinstance(meta, dict) else None
        if isinstance(name, str) and name.startswith(SCOPE):
            found.setdefault(name, []).append((base, meta.get("version")))
    return found


def compared_files(base):
    paths = []
    for walk_base, dirs, files in os.walk(os.path.join(base, "src")):
        dirs.sort()
        paths += [os.path.relpath(os.path.join(walk_base, f), base) for f in sorted(files)]
    if os.path.lexists(os.path.join(base, "cordis.patch.yml")):
        paths.append("cordis.patch.yml")
    return paths


def read_regular(path):
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    with open(path, "rb") as handle:
        return handle.read()


def main(installed_root, tag_root):
    tag = find_packages(tag_root)
    summary = {"packages": 0, "files": 0, "identical": 0, "different": [], "not_in_tag": [],
               "ambiguous_in_tag": [], "version_differs": []}
    for name, copies in sorted(find_packages(installed_root).items()):
        for base, version in copies:
            summary["packages"] += 1
            if name not in tag:
                summary["not_in_tag"].append(name)
                continue
            if len(tag[name]) != 1:
                summary["ambiguous_in_tag"].append(name)
                continue
            tag_base, tag_version = tag[name][0]
            if version != tag_version:
                summary["version_differs"].append([name, version, tag_version])
            bad = [rel for rel in compared_files(base)
                   if read_regular(os.path.join(base, rel)) is None
                   or read_regular(os.path.join(base, rel)) != read_regular(os.path.join(tag_base, rel))]
            summary["files"] += len(compared_files(base))
            if bad:
                summary["different"].append([name, bad[:5], len(bad)])
            else:
                summary["identical"] += 1
    print(json.dumps(summary, indent=1, sort_keys=True))
    # Packages published outside the repository (not_in_tag) are listed for review, not failed here.
    clean = not (summary["different"] or summary["ambiguous_in_tag"])
    return 0 if clean and summary["packages"] else 1


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    raise SystemExit(main(sys.argv[1], sys.argv[2]))
