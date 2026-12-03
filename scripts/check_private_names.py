#!/usr/bin/env python3
"""Stop a commit that contains a private client or colleague name.

Run by the local pre-commit hook (.git/hooks/pre-commit). It reads the names from
private/client_names.txt (never pushed) and checks every staged file, including the
text inside .pptx, .docx, .xlsx and .zip files. If that file is missing (for example on
a colleague's machine), it does nothing.

Run it by hand to check the whole repository instead of the staged files:

    python scripts/check_private_names.py --all

The same file holds the replacements that scripts/sync_plugin_skill.py uses to mask the
colleague copy of the skill; load_private_names() is shared with that script.
Standard library only.
"""
import io
import os
import re
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRIVATE = os.path.join(ROOT, "private", "client_names.txt")
ZIP_EXT = (".pptx", ".docx", ".xlsx", ".potx", ".dotx", ".zip")
TEXT_IN_ZIP = (".xml", ".rels", ".md", ".txt", ".py", ".js", ".json", ".html", ".csv")


def load_private_names(path=PRIVATE):
    """Return (blocked names, [(real, mock), ...]) or None if the file is missing."""
    if not os.path.exists(path):
        return None
    blocked, pairs = [], []
    with open(path, encoding="utf-8") as f:
        for raw in f:
            line = raw.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            if line.lower().startswith("block:"):
                name = line.split(":", 1)[1].strip()
                if name:
                    blocked.append(name)
            elif " => " in line:
                real, mock = line.split(" => ", 1)
                pairs.append((real, mock))
    return blocked, pairs


def blocked_pattern(blocked):
    if not blocked:
        return None
    alts = "|".join(re.escape(b) for b in sorted(blocked, key=len, reverse=True))
    return re.compile(r"(?<![A-Za-z0-9])(" + alts + r")(?![A-Za-z0-9])", re.I)


def find_hits(text, pat):
    hits = []
    for n, line in enumerate(text.splitlines(), 1):
        for m in pat.finditer(line):
            hits.append((n, m.group(1)))
    return hits


def texts_in(name, data):
    """Yield (label, text) for a file's content, looking inside Office and zip files."""
    if name.lower().endswith(ZIP_EXT):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for part in z.namelist():
                    if part.lower().endswith(TEXT_IN_ZIP) or part.lower().endswith(ZIP_EXT):
                        inner = z.read(part)
                        for label, text in texts_in(part, inner):
                            yield f"{name} > {label}", text
        except zipfile.BadZipFile:
            pass
        return
    if b"\0" in data[:4096]:
        return  # other binary files (images, fonts)
    yield name, data.decode("utf-8", errors="replace")


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def main():
    loaded = load_private_names()
    if loaded is None:
        return 0
    pat = blocked_pattern(loaded[0])
    if pat is None:
        return 0

    if "--all" in sys.argv:
        names = git("ls-files", "-z").decode("utf-8").split("\0")
        read = lambda n: open(os.path.join(ROOT, n), "rb").read()
    else:
        names = git("diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").decode("utf-8").split("\0")
        read = lambda n: git("show", f":{n}")
    names = [n for n in names if n]

    problems = []
    for name in names:
        for label, text in texts_in(name, read(name)):
            for line_no, word in find_hits(text, pat):
                problems.append(f"  {label}, line {line_no}: {word}")

    if problems:
        print("Commit stopped: these files contain private client or colleague names")
        print("(listed in private/client_names.txt):")
        print("\n".join(problems[:50]))
        if len(problems) > 50:
            print(f"  ... and {len(problems) - 50} more")
        print("Mask or remove them, or unstage the file, then commit again.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
