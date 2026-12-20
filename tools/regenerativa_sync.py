#!/usr/bin/env python3
"""Keep the English and Italian texts of ReGenerativa 2.0 in step.

The two folders hold the same eleven files, written line for line in parallel:
    ReGenerativa 2.0/             English, the working text
    ReGenerativa 2.0 - Italiano/  Italian, the text that is adopted, filed and signed

Usage (from anywhere):
    python3 tools/regenerativa_sync.py            check: report what is out of step (exit 1 if anything is)
    python3 tools/regenerativa_sync.py mark       record the current state as "in step" (after both sides are updated)
    python3 tools/regenerativa_sync.py mark --force   record even if the structure checks fail

How it works
    Only the body of each file counts (frontmatter is ignored, so date bumps do not matter).
    1. Structure: both sides must have the same number of lines, clause numbers, headings,
       table rows, links, signature blanks, and the same figures.
    2. Drift: each line is fingerprinted when you run "mark". "check" then shows every line
       that changed on one side since the last mark, next to the line at the same position
       on the other side, so you know exactly what to translate.
"""
import collections
import datetime
import difflib
import hashlib
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EN_DIR = os.path.join(ROOT, "ReGenerativa 2.0")
IT_DIR = os.path.join(ROOT, "ReGenerativa 2.0 - Italiano")
MANIFEST = os.path.join(ROOT, "tools", "regenerativa_sync.json")

PAIRS = [
    ("00 Read Me First", "00 Leggimi"),
    ("01 Charter", "01 Carta"),
    ("02 Rulebook", "02 Regolamento"),
    ("03 Agreement - Lending a Resource", "03 Accordo - Comodato di una risorsa"),
    ("04 Agreement - Joining", "04 Accordo - Adesione"),
    ("05 Agreement - Caring for a Resource", "05 Accordo - Cura di una risorsa"),
    ("06 Agreement - Running an Activity", "06 Accordo - Attività"),
    ("07 Sheets", "07 Schede"),
    ("08 Compliance", "08 Adempimenti"),
    ("09 Safeguarding Policy", "09 Politica di tutela"),
    ("10 Regenerative Impact Framework", "10 Quadro di impatto rigenerativo"),
]


def body_lines(path):
    """Non-empty lines of the file body (everything after the frontmatter)."""
    text = io.open(path, encoding="utf-8").read()
    if text.startswith("---\n"):
        text = text[text.index("\n---\n", 4) + 5:]
    return [ln.strip() for ln in text.splitlines() if ln.strip()]


def fingerprint(line):
    return hashlib.sha1(line.encode("utf-8")).hexdigest()[:12]


def figures(lines):
    """Every number in the text, with thousands separators removed (1,000 and 1.000 are the same)."""
    found = collections.Counter()
    for ln in lines:
        for raw in re.findall(r"\d+(?:[.,]\d+)*", ln):
            found[re.sub(r"[.,](?=\d{3}(?!\d))", "", raw)] += 1
    return found


def structure(lines):
    text = "\n".join(lines)
    return {
        "lines": len(lines),
        "clauses": re.findall(r"(?m)^(\d{1,2}\.\d{1,2}) \*\*", text),
        "headings": [len(m) for m in re.findall(r"(?m)^(#{1,4}) ", text)],
        "table rows": sum(1 for ln in lines if ln.startswith("|")),
        "lettered points": re.findall(r"(?m)^\(([a-z])\) \*\*", text),
        "links": len(re.findall(r"\[\[", text)),
        "signature blanks": text.count("______"),
    }


def compare_structure(en, it):
    problems = []
    s_en, s_it = structure(en), structure(it)
    for key in s_en:
        if s_en[key] != s_it[key]:
            a, b = s_en[key], s_it[key]
            if isinstance(a, list):
                a, b = "%d items" % len(a), "%d items" % len(b)
            problems.append("%s differ: English %s, Italian %s" % (key, a, b))
    f_en, f_it = figures(en), figures(it)
    if f_en != f_it:
        only_en = sorted((f_en - f_it).elements())
        only_it = sorted((f_it - f_en).elements())
        problems.append("figures differ: only in English %s; only in Italian %s" % (only_en[:12], only_it[:12]))
    return problems


def changed(old_prints, lines):
    """Indexes of current lines that are new or changed since the last mark, plus a count of removed lines."""
    new_prints = [fingerprint(ln) for ln in lines]
    touched, removed = [], 0
    for tag, _i1, _i2, j1, j2 in difflib.SequenceMatcher(None, old_prints, new_prints, autojunk=False).get_opcodes():
        if tag in ("replace", "insert"):
            touched.extend(range(j1, j2))
        if tag in ("replace", "delete"):
            removed += max(0, (_i2 - _i1) - (j2 - j1))
    return touched, removed


def clip(s, n=150):
    return s if len(s) <= n else s[: n - 1] + "…"


def load_manifest():
    if os.path.exists(MANIFEST):
        return json.load(io.open(MANIFEST, encoding="utf-8"))
    return {"pairs": {}}


def check():
    manifest = load_manifest()
    dirty = False
    for en_name, it_name in PAIRS:
        en_path = os.path.join(EN_DIR, en_name + ".md")
        it_path = os.path.join(IT_DIR, it_name + ".md")
        notes = []
        if not os.path.exists(en_path) or not os.path.exists(it_path):
            notes.append("MISSING: " + (en_path if not os.path.exists(en_path) else it_path))
        else:
            en, it = body_lines(en_path), body_lines(it_path)
            notes += ["STRUCTURE: " + p for p in compare_structure(en, it)]
            rec = manifest["pairs"].get(en_name)
            if rec is None:
                notes.append("NEVER MARKED: run 'mark' once both sides are in step")
            else:
                same_length = len(en) == len(it)
                for side, lines, other, old in (("English", en, it, rec["en"]), ("Italian", it, en, rec["it"])):
                    touched, removed = changed(old, lines)
                    target = "Italian" if side == "English" else "English"
                    if removed:
                        notes.append("%s: %d line(s) removed since %s; remove the matching %s line(s)" % (side, removed, rec["synced"], target))
                    for i in touched:
                        notes.append("%s line %d changed since %s -> update the %s:" % (side, i + 1, rec["synced"], target))
                        notes.append("      %s: %s" % (side[:2].upper(), clip(lines[i])))
                        if same_length:
                            notes.append("      %s: %s" % (target[:2].upper(), clip(other[i])))
        if notes:
            dirty = True
            print("\n%s  <->  %s" % (en_name, it_name))
            for n in notes:
                print("  " + n)
    if dirty:
        print("\nOut of step. Update the other side, then run:  python3 tools/regenerativa_sync.py mark")
        return 1
    print("In step: %d file pairs, English and Italian match line for line (last marked %s)." % (
        len(PAIRS), max(r["synced"] for r in manifest["pairs"].values())))
    return 0


def mark(force=False):
    pairs = {}
    for en_name, it_name in PAIRS:
        en = body_lines(os.path.join(EN_DIR, en_name + ".md"))
        it = body_lines(os.path.join(IT_DIR, it_name + ".md"))
        problems = compare_structure(en, it)
        if problems and not force:
            print("Not marked: %s <-> %s" % (en_name, it_name))
            for p in problems:
                print("  STRUCTURE: " + p)
            return 1
        pairs[en_name] = {
            "italian": it_name,
            "synced": datetime.date.today().isoformat(),
            "en": [fingerprint(ln) for ln in en],
            "it": [fingerprint(ln) for ln in it],
        }
    old = load_manifest()["pairs"]
    for name, rec in pairs.items():
        if name in old and old[name]["en"] == rec["en"] and old[name]["it"] == rec["it"]:
            rec["synced"] = old[name]["synced"]
    with io.open(MANIFEST, "w", encoding="utf-8") as fh:
        json.dump({"pairs": pairs}, fh, ensure_ascii=False, indent=0)
        fh.write("\n")
    print("Marked %d file pairs as in step." % len(pairs))
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "mark":
        sys.exit(mark(force="--force" in args))
    sys.exit(check())
