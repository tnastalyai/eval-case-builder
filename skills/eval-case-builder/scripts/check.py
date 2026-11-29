"""The gate before a person confirms cases.

Usage: check.py <dir> [--prompt FILE ...]

<dir> is the .eval-cases folder of a project. Prints every problem found and
exits 1, or prints one OK line and exits 0. The rules are the
functions below, one group of findings each.

Standard library only. No network, no model calls.
"""

import argparse
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

sys.dont_write_bytecode = True
import caselib  # noqa: E402


def _blank(value):
    return value is None or not value.strip()


def _iso_date(value):
    """True for a calendar date written as YYYY-MM-DD."""
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip())) and bool(date.fromisoformat(value.strip()))
    except ValueError:
        return False


def adapter_check(dir):
    """Run "<dir>/adapter.py check" in the project root; return findings."""
    dir = Path(dir).resolve()
    done = subprocess.run(
        [sys.executable, str(dir / "adapter.py"), "check"],
        cwd=dir.parent, capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if done.returncode == 0:
        return []
    output = (done.stdout + done.stderr).strip() or "no output"
    lines = "\n".join("    " + line for line in output.splitlines())
    return [f"adapter.py check exited with code {done.returncode}, "
            f"so the project cannot load the staged cases:\n{lines}"]


def staged_copies(cases, registry, prompts):
    """Findings for staged cases that copy another case or a prompt example.

    Args:
        cases: all case dicts.
        registry: dict from caselib.load_registry.
        prompts: list of (file name, text).
    """
    staged = {case["id"] for case in cases if case["staged"]}
    found = []
    for pair in caselib.similar_pairs(cases, registry=registry):
        if pair["class"] not in ("duplicate", "conflict"):
            continue
        if pair["b"] in staged:
            id, other = pair["b"], pair["a"]
        elif pair["a"] in staged:
            id, other = pair["a"], pair["b"]
        else:
            continue
        if pair["class"] == "duplicate":
            what = f"is a duplicate of {other!r}"
        else:
            what = f"conflicts with {other!r}: same input fields, different expected result"
        found.append(f"{id}: staged case {what} (similarity {pair['score']:.2f})")
    texts = [text for _, text in prompts]
    for hit in caselib.prompt_reuse([c for c in cases if c["staged"]], texts):
        found.append(f"{hit['id']}: staged case repeats {hit['words']} words in a row "
                     f"from the prompt {prompts[hit['prompt']][0]}: \"{hit['text']}\"")
    return found


def registry_rows(cases, registry):
    """Findings for cases without a row, rows without a case, and row contents."""
    by_id = {case["id"]: case for case in cases}
    found = []
    for case in cases:
        row = registry.get(case["id"])
        if row is None:
            found.append(f"{case['id']}: case has no row in registry.jsonl")
        elif case["staged"] and row["status"] != "proposed":
            found.append(f"{case['id']}: staged case has status {row['status']!r}, expected 'proposed'")
        elif case["staged"]:
            continue
        elif row["status"] == "proposed":
            found.append(f"{case['id']}: proposed case is in the real set; "
                         "confirm it or move it back to staging")
        elif row["status"] == "rejected":
            found.append(f"{case['id']}: rejected case still has a file in the real set")
    for id, row in registry.items():
        if id not in by_id and row["status"] != "rejected":
            found.append(f"{id}: registry row points at a case that does not exist")
        if row["status"] == "confirmed":
            missing = [key for key in ("confirmed_by", "confirmed_on", "expected_source") if _blank(row[key])]
            if missing:
                found.append(f"{id}: status 'confirmed' without {', '.join(missing)}")
        if row["status"] == "proposed" and _blank(row["expected_source"]):
            found.append(f"{id}: proposed case has no expected_source")
        if not _blank(row["confirmed_by"]) and not caselib.is_person(row["confirmed_by"]):
            found.append(f"{id}: confirmed_by is {row['confirmed_by']!r}; only a person confirms")
        if not _blank(row["confirmed_on"]) and not _iso_date(row["confirmed_on"]):
            found.append(f"{id}: confirmed_on is {row['confirmed_on']!r}, expected a date like 2026-11-29")
    return found


def pair_rules(cases, registry):
    """Findings for pairs that point nowhere, are not recorded on both cases,
    or do not fit their kind: a bounding pair expects different results, a
    variant pair differs in an input field, an invariant pair expects the
    same result for a changed input."""
    ids = {case["id"]: case for case in cases}
    found, mismatched, seen = [], set(), set()
    for id, row in registry.items():
        if row["status"] == "rejected":
            continue
        for pair in row["pairs"]:
            other, kind = pair["id"], pair["kind"]
            if other == id:
                found.append(f"{id}: pair points at the case itself")
                continue
            if other not in ids:
                found.append(f"{id}: pair points at {other!r}, a case that does not exist")
                continue
            back = [p["kind"] for p in registry.get(other, {}).get("pairs", []) if p["id"] == id]
            if not back:
                found.append(f"{id}: {kind} pair with {other!r} is not recorded on {other!r}")
            elif kind not in back and frozenset((id, other)) not in mismatched:
                mismatched.add(frozenset((id, other)))
                found.append(f"{id}: pair with {other!r} is {kind!r} here and {back[0]!r} on {other!r}")
            if id not in ids or (frozenset((id, other)), kind) in seen:
                continue
            seen.add((frozenset((id, other)), kind))
            if kind == "bounding" and ids[id]["expected_fields"] == ids[other]["expected_fields"]:
                found.append(f"{id}: bounding pair with {other!r} has the same expected fields; "
                             "a bounding pair expects the opposite behaviour")
            if kind == "invariant" and ids[id]["expected_fields"] != ids[other]["expected_fields"]:
                found.append(f"{id}: invariant pair with {other!r} has different expected fields; "
                             "an invariant pair expects the same result despite a change in the input")
            if kind == "invariant" and (ids[id]["input"], ids[id]["input_fields"]) == (
                    ids[other]["input"], ids[other]["input_fields"]):
                found.append(f"{id}: invariant pair with {other!r} has the same input; nothing was changed")
            if kind == "variant" and ids[id]["input_fields"] == ids[other]["input_fields"]:
                found.append(f"{id}: variant pair with {other!r} has the same input fields; "
                             "a variant changes one input field")
    return found


def quote_rules(cases, registry, sources, prompts):
    """Findings for proposed cases whose expected_source quotes words that are
    in no source text, prompt file or case input. Skipped (no findings) when
    the adapter has no "sources" command."""
    if sources is None:
        return []
    haystacks = [s["text"] for s in sources] + [text for _, text in prompts] + [c["input"] for c in cases]
    found = []
    for id, row in registry.items():
        if row["status"] == "proposed":
            for quote in caselib.missing_quotes(row["expected_source"], haystacks):
                found.append(f"{id}: expected_source quotes words found in no source: \"{quote}\"")
    return found


def tag_rules(cases, registry, dimensions):
    """Findings that need dimensions.json (none without the file): dimensions
    nobody approved, tags that are not in it, and proposed or confirmed cases
    with a missing tag. Existing cases may stay untagged."""
    if dimensions is None:
        return []
    found = []
    if _blank(dimensions["approved_by"]):
        found.append("dimensions.json: approved_by is empty; the user approves the dimensions first")
    after = caselib.gaps(cases, registry, dimensions)["after"]
    for tag in after["missing_tags"]:
        status = registry.get(tag["id"], {}).get("status")
        if status in ("proposed", "confirmed"):
            found.append(f"{tag['id']}: {status} case has no tag for {tag['dimension']!r}")
    for tag in after["unknown_tags"]:
        if tag["value"] is None:
            found.append(f"{tag['id']}: tag names the dimension {tag['dimension']!r}, "
                         "which is not in dimensions.json")
        else:
            found.append(f"{tag['id']}: tag {tag['dimension']}={tag['value']!r} "
                         "is not a value in dimensions.json")
    return found


def check(dir, prompt_paths=()):
    """Return the list of findings for one .eval-cases folder.

    Raises:
        caselib.CaseError: an input cannot be read at all.
    """
    cases = caselib.load_cases(dir)
    registry = caselib.load_registry(dir)
    dimensions = caselib.load_dimensions(dir)
    prompts = [(str(path), caselib.read_text(path, "prompt file")) for path in prompt_paths]
    return (
        adapter_check(dir)
        + staged_copies(cases, registry, prompts)
        + registry_rows(cases, registry)
        + tag_rules(cases, registry, dimensions)
        + pair_rules(cases, registry)
        + quote_rules(cases, registry, caselib.load_sources(dir), prompts)
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check an .eval-cases folder before cases are confirmed.")
    parser.add_argument("dir", help="the .eval-cases folder")
    parser.add_argument("--prompt", nargs="+", action="extend", default=[], metavar="FILE",
                        help="prompt files; staged cases must not repeat their examples")
    args = parser.parse_args(argv)
    try:
        found = check(args.dir, args.prompt)
    except caselib.CaseError as error:
        sys.exit(f"check.py: {error}")
    if found:
        print(f"check.py: {len(found)} problem{'s' if len(found) != 1 else ''}")
        for line in found:
            print(f"- {line}")
        return 1
    print("check.py: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
