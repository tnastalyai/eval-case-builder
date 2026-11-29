"""Shared code for report.py and check.py.

Loads the case rows, the registry and the dimensions of one project, and
computes everything the report shows: similar pairs, prompt reuse, independent
cases, gaps, summaries and the detectable difference.

Standard library only. No network, no model calls.

Common shapes:
    case      dict with the keys of "Case rows" in references/formats.md
    registry  dict mapping case id -> registry row (see load_registry)
    pair      dict {"a": id, "b": id, "score": float, "class": str, "kind": str | None}
"""

import json
import math
import re
import subprocess
import sys
import unicodedata
from functools import lru_cache
from itertools import combinations, product
from pathlib import Path
from statistics import NormalDist

STATUSES = ("existing", "proposed", "confirmed", "rejected")
ORIGINS = ("human", "model", "production", "unknown")
PAIR_KINDS = ("bounding", "variant", "invariant")
NO_CATEGORY = ""  # key used in category counts for cases whose category is null
# The allowed entries of "basis" in dimensions.json. The first two are evidence
# of what really happens; dimensions without either are hypotheses.
REAL_BASIS = ("observed failures", "real data")
BASIS = REAL_BASIS + ("existing category field", "output schema", "prompt", "code")
THRESHOLD = 0.5    # default lowest similarity score that is reported
SAME_TEXT = 0.9    # undeclared variants scoring this or more count as one independent case
# Words that mean "not a person" in confirmed_by, matched against its words in lower case.
NOT_A_PERSON = ("model", "claude", "assistant", "agent", "gpt", "chatgpt", "llm", "bot",
                "gemini", "copilot", "llama")

_CASE_KEYS = {
    "id": str,
    "path": str,
    "input": str,
    "expected": str,
    "input_fields": dict,
    "expected_fields": dict,
    "category": (str, type(None)),
    "staged": bool,
}


class CaseError(ValueError):
    """Malformed adapter output, registry or dimensions. The message is one line."""


# --- loading ---------------------------------------------------------------


def read_text(path, what="file"):
    """Return the text of a UTF-8 file, or raise CaseError naming the file."""
    try:
        return Path(path).read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise CaseError(f"{what} {path} is not UTF-8 text") from None
    except OSError as error:
        raise CaseError(f"{what} {path} cannot be read ({error.strerror})") from None


def _json_lines(text, where):
    """Yield (line number, object) for each non-empty line of JSON Lines text."""
    for number, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as error:
            raise CaseError(f"{where} line {number}: not valid JSON ({error.msg})") from None
        if not isinstance(row, dict):
            raise CaseError(f"{where} line {number}: expected a JSON object")
        yield number, row


def load_cases(dir):
    """Run "<dir>/adapter.py export" and return the validated case rows.

    Args:
        dir: path of the .eval-cases folder. The adapter runs with the parent
            of dir (the project root) as its working directory.

    Returns:
        list of case dicts in the order printed, each with exactly the keys
        id, path, input, expected (str), input_fields, expected_fields (dict),
        category (str or None) and staged (bool).

    Raises:
        CaseError: the adapter is missing or exits non-zero, its output is
            not UTF-8, a line is not a JSON object, a key is missing or has
            the wrong type, or an id repeats. The message names the line and
            the case id.
    """
    dir = Path(dir).resolve()
    adapter = dir / "adapter.py"
    if not adapter.is_file():
        raise CaseError(f"{adapter}: adapter not found")
    done = subprocess.run(
        [sys.executable, str(adapter), "export"],
        cwd=dir.parent, capture_output=True,
    )
    if done.returncode != 0:
        lines = done.stderr.decode("utf-8", errors="replace").strip().splitlines()
        detail = lines[-1] if lines else "no error output"
        raise CaseError(f"adapter.py export exited with code {done.returncode}: {detail}")
    try:
        output = done.stdout.decode("utf-8")
    except UnicodeDecodeError:
        raise CaseError("adapter.py export: the output is not UTF-8 text") from None
    cases, seen = [], set()
    for number, row in _json_lines(output, "adapter.py export"):
        where = f"adapter.py export line {number}"
        if isinstance(row.get("id"), str):
            where += f" (id {row['id']!r})"
        for key, kind in _CASE_KEYS.items():
            if key not in row:
                raise CaseError(f"{where}: missing key {key!r}")
            if not isinstance(row[key], kind):
                raise CaseError(f"{where}: key {key!r} has the wrong type")
        if not row["id"]:
            raise CaseError(f"{where}: empty id")
        if row["id"] in seen:
            raise CaseError(f"{where}: duplicate id")
        seen.add(row["id"])
        cases.append({key: row[key] for key in _CASE_KEYS})
    return cases


def _optional_text(row, key, where):
    if not isinstance(row[key], (str, type(None))):
        raise CaseError(f"{where}: {key!r} must be a string or null")


def load_registry(dir):
    """Read and validate <dir>/registry.jsonl.

    Args:
        dir: path of the .eval-cases folder.

    Returns:
        dict mapping case id -> row, in file order. Every row has the keys
        id, status, origin, tags (dict: dimension -> value id or list of ids),
        pairs (list of {"id", "kind"}), expected_source, confirmed_by,
        confirmed_on (str or None) and note (str). Only id, status and origin
        are required in the file; the others are filled with empty defaults.

    Raises:
        CaseError: the file is missing or not UTF-8, or a row has bad JSON,
            a missing or repeated id, an unknown status, origin or pair kind,
            a value of the wrong type, or list tags of different lengths.
            Only the shape is checked here. Rules that relate
            rows to each other or to the cases (pairs recorded on both sides,
            confirmed rows with a confirmer, tags that exist in the
            dimensions) are left to check.py.
    """
    path = Path(dir) / "registry.jsonl"
    if not path.is_file():
        raise CaseError(f"{path}: registry not found")
    registry = {}
    for number, raw in _json_lines(read_text(path), "registry.jsonl"):
        where = f"registry.jsonl line {number}"
        if not isinstance(raw.get("id"), str) or not raw["id"]:
            raise CaseError(f"{where}: missing or empty 'id'")
        where += f" (id {raw['id']!r})"
        if raw["id"] in registry:
            raise CaseError(f"{where}: duplicate id")
        row = {"tags": {}, "pairs": [], "expected_source": None,
               "confirmed_by": None, "confirmed_on": None, "note": ""}
        row.update(raw)
        if row.get("status") not in STATUSES:
            raise CaseError(f"{where}: status must be one of {', '.join(STATUSES)}")
        if row.get("origin") not in ORIGINS:
            raise CaseError(f"{where}: origin must be one of {', '.join(ORIGINS)}")
        if not isinstance(row["tags"], dict):
            raise CaseError(f"{where}: 'tags' must be an object")
        for name, value in row["tags"].items():
            values = value if isinstance(value, list) else [value]
            if not values or not all(isinstance(v, str) for v in values):
                raise CaseError(f"{where}: tag {name!r} must be a value id or a non-empty list of ids")
        if len({len(value) for value in row["tags"].values() if isinstance(value, list)}) > 1:
            raise CaseError(f"{where}: list tags must have the same length, "
                            "because entry i of each list describes situation i")
        if not isinstance(row["pairs"], list):
            raise CaseError(f"{where}: 'pairs' must be a list")
        for pair in row["pairs"]:
            if (not isinstance(pair, dict) or not isinstance(pair.get("id"), str)
                    or pair.get("kind") not in PAIR_KINDS):
                raise CaseError(f"{where}: each pair needs an 'id' and a 'kind' of {', '.join(PAIR_KINDS)}")
        for key in ("expected_source", "confirmed_by", "confirmed_on"):
            _optional_text(row, key, where)
        if not isinstance(row["note"], str):
            raise CaseError(f"{where}: 'note' must be a string")
        registry[row["id"]] = row
    return registry


def load_dimensions(dir):
    """Read and validate <dir>/dimensions.json.

    Args:
        dir: path of the .eval-cases folder.

    Returns:
        None when the file does not exist, otherwise the parsed dict with the
        keys of formats.md: feature, dimensions (list of {"name", "role",
        "question", "values": [{"id", "description", "negative"?}]}),
        excluded (list of {"cell": {dimension: value id}, "reason"}), basis,
        approved_by, approved_on, tags_checked_by. "excluded" and "basis"
        default to empty lists, the last three to None.

    Raises:
        CaseError: not UTF-8, bad JSON, not two to four dimensions, not exactly one with
            role "behaviour", a role other than behaviour or input, repeated
            names or value ids, not two to six values, a "negative" that is
            not a boolean, an excluded cell that does not name exactly two
            known dimensions with known values and a reason, a basis entry
            that is not in BASIS, or an approved_by, approved_on or
            tags_checked_by that is neither a string nor null.
    """
    path = Path(dir) / "dimensions.json"
    if not path.is_file():
        return None
    where = "dimensions.json"
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError as error:
        raise CaseError(f"{where}: not valid JSON ({error.msg}, line {error.lineno})") from None
    if not isinstance(data, dict) or not isinstance(data.get("dimensions"), list):
        raise CaseError(f"{where}: expected an object with a 'dimensions' list")
    dimensions = data["dimensions"]
    if not 2 <= len(dimensions) <= 4:
        raise CaseError(f"{where}: needs two to four dimensions, found {len(dimensions)}")
    values_of = {}
    for index, dimension in enumerate(dimensions, 1):
        if not isinstance(dimension, dict) or not isinstance(dimension.get("name"), str) or not dimension["name"]:
            raise CaseError(f"{where}: dimension {index} has no 'name'")
        name = dimension["name"]
        if name in values_of:
            raise CaseError(f"{where}: dimension {name!r} appears twice")
        if dimension.get("role") not in ("behaviour", "input"):
            raise CaseError(f"{where}: dimension {name!r} needs role 'behaviour' or 'input'")
        values = dimension.get("values")
        if not isinstance(values, list) or not 2 <= len(values) <= 6:
            raise CaseError(f"{where}: dimension {name!r} needs two to six values")
        ids = []
        for value in values:
            if not isinstance(value, dict) or not isinstance(value.get("id"), str) or not value["id"]:
                raise CaseError(f"{where}: dimension {name!r} has a value without an 'id'")
            if not isinstance(value.get("negative", False), bool):
                raise CaseError(f"{where}: value {value['id']!r} of {name!r}: 'negative' must be true or false")
            ids.append(value["id"])
        if len(set(ids)) != len(ids):
            raise CaseError(f"{where}: dimension {name!r} repeats a value id")
        values_of[name] = ids
    behaviours = [d["name"] for d in dimensions if d["role"] == "behaviour"]
    if len(behaviours) != 1:
        raise CaseError(f"{where}: exactly one dimension must have role 'behaviour', found {len(behaviours)}")
    data.setdefault("excluded", [])
    data.setdefault("basis", [])
    for key in ("approved_by", "approved_on", "tags_checked_by"):
        data.setdefault(key, None)
        _optional_text(data, key, where)
    if not isinstance(data["excluded"], list):
        raise CaseError(f"{where}: 'excluded' must be a list")
    for index, entry in enumerate(data["excluded"], 1):
        label = f"{where}: excluded entry {index}"
        if not isinstance(entry, dict) or not isinstance(entry.get("cell"), dict):
            raise CaseError(f"{label} needs a 'cell' object")
        if not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
            raise CaseError(f"{label} needs a 'reason'")
        cell = entry["cell"]
        if len(cell) != 2:
            raise CaseError(f"{label}: a cell names exactly two dimensions")
        for name, value in cell.items():
            if name not in values_of:
                raise CaseError(f"{label}: unknown dimension {name!r}")
            if value not in values_of[name]:
                raise CaseError(f"{label}: unknown value {value!r} of {name!r}")
    if not isinstance(data["basis"], list):
        raise CaseError(f"{where}: 'basis' must be a list")
    for entry in data["basis"]:
        if entry not in BASIS:
            raise CaseError(f"{where}: basis entry {entry!r} is not one of: {', '.join(BASIS)}")
    return data


# --- similarity ------------------------------------------------------------


def _words(text):
    """The words of a text: Unicode-normalised (NFKC), case-folded runs of word characters."""
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


def word_ngrams(text, n=3):
    """Return the set of word n-grams of the normalised text.

    Args:
        text: any string. It is normalised (NFKC), case-folded and split
            into runs of word characters; punctuation is dropped.
        n: words per n-gram.

    Returns:
        set of tuples of words. A text with fewer than n words gives one
        shorter tuple holding all its words; a text with no words gives an
        empty set.
    """
    words = _words(text)
    if not words:
        return set()
    if len(words) < n:
        return {tuple(words)}
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


def jaccard(a, b):
    """Return the Jaccard similarity of two sets, 0.0 when either is empty."""
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _declared(registry):
    """Map frozenset({id, id}) -> kind for every pair in the registry.

    A pair counts when either row lists it. If the two rows disagree on the
    kind, "bounding" wins, so that a disputed pair never merges two cases.
    """
    kinds = {}
    for row in (registry or {}).values():
        for pair in row["pairs"]:
            key = frozenset((row["id"], pair["id"]))
            if len(key) == 2 and kinds.get(key) != "bounding":
                kinds[key] = pair["kind"]
    return kinds


def similar_pairs(cases, threshold=0.5, registry=None):
    """Find pairs of cases with similar input and classify each pair.

    Similarity is Jaccard on word 3-grams of the normalised input (see
    word_ngrams). Two inputs that are the same text after normalising case,
    Unicode form and whitespace score 1.0 whatever they contain, so empty and
    punctuation-only inputs are compared too. Paraphrases are not caught, an
    input of one or two words matches only an input with the same words, and
    text written without spaces between words is one word.

    Args:
        cases: list of case dicts. Pass only the cases to compare; staged
            cases are compared like any other.
        threshold: lowest score that is reported.
        registry: dict from load_registry, or None. Without it no pair can be
            classified "declared".

    Returns:
        list of {"a": id, "b": id, "score": float, "class": str, "kind": str | None},
        highest score first, a before b in the order of cases. "class" is
            "declared"   the registry lists the pair; "kind" is then
                         "bounding" or "variant" (checked before the others)
            "duplicate"  equal input_fields and equal expected_fields
            "conflict"   equal input_fields, different expected_fields
            "variant"    different input_fields, not declared
        "kind" is None unless the class is "declared".
    """
    declared = _declared(registry)
    grams = [word_ngrams(case["input"]) for case in cases]
    texts = [" ".join(unicodedata.normalize("NFKC", case["input"]).casefold().split()) for case in cases]
    pairs = []
    for i, j in combinations(range(len(cases)), 2):
        score = 1.0 if texts[i] == texts[j] else jaccard(grams[i], grams[j])
        if score < threshold:
            continue
        a, b = cases[i], cases[j]
        kind = declared.get(frozenset((a["id"], b["id"])))
        if kind:
            label = "declared"
        elif a["input_fields"] != b["input_fields"]:
            label = "variant"
        elif a["expected_fields"] != b["expected_fields"]:
            label = "conflict"
        else:
            label = "duplicate"
        pairs.append({"a": a["id"], "b": b["id"], "score": score, "class": label, "kind": kind})
    pairs.sort(key=lambda pair: -pair["score"])
    return pairs


def prompt_reuse(cases, prompt_texts, min_run=10):
    """Find cases whose input repeats a long run of words from a prompt.

    Args:
        cases: list of case dicts.
        prompt_texts: list of prompt strings (file contents, not paths).
        min_run: fewest consecutive words that count as reuse. Words are
            normalised as in word_ngrams.

    Returns:
        list of {"id": case id, "prompt": index into prompt_texts,
        "words": length of the longest shared run, "text": that run as
        normalised words joined by spaces}, one entry per case and prompt
        that share a run, in the order of cases. An input shorter than
        min_run words matches only when it has at least three words and the
        prompt holds all of them in a row.
    """
    found = []
    prompts = [_words(text) for text in prompt_texts]
    prompt_runs = [
        {tuple(words[i:i + min_run]) for i in range(len(words) - min_run + 1)}
        for words in prompts
    ]
    for case in cases:
        words = _words(case["input"])
        for index, runs in enumerate(prompt_runs):
            # Consecutive hits extend one shared run by a word each.
            best_start, best_length, start = 0, 0, None
            for i in range(len(words) - min_run + 2):
                hit = i <= len(words) - min_run and tuple(words[i:i + min_run]) in runs
                if hit and start is None:
                    start = i
                if not hit and start is not None:
                    length = i - 1 - start + min_run
                    if length > best_length:
                        best_start, best_length = start, length
                    start = None
            if 3 <= len(words) < min_run and any(
                    prompts[index][i:i + len(words)] == words for i in range(len(prompts[index]))):
                best_length = len(words)
            if best_length:
                found.append({
                    "id": case["id"], "prompt": index, "words": best_length,
                    "text": " ".join(words[best_start:best_start + best_length]),
                })
    return found


def independent_count(cases, registry):
    """Count the independent cases among the given cases.

    Cases are linked when the registry declares them a "variant" pair
    (whatever their similarity score), when similar_pairs finds them to be a
    "duplicate" at the default THRESHOLD, or when it finds an undeclared
    "variant" whose text is nearly the same (score SAME_TEXT or more). Each
    connected set counts once. Bounding pairs, conflicts and undeclared
    variants with a lower score do not link. The result does not depend on
    the threshold the report is shown with.

    Args:
        cases: list of case dicts to count. Links to cases outside this list
            are ignored, so pass the unstaged cases for the figure of the
            real set and all cases for the figure after confirmation.
        registry: dict from load_registry, or None.

    Returns:
        int, the number of connected sets (0 for no cases).
    """
    parent = {case["id"]: case["id"] for case in cases}

    def find(node):
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    links = [tuple(key) for key, kind in _declared(registry).items() if kind == "variant"]
    links += [(pair["a"], pair["b"]) for pair in similar_pairs(cases, THRESHOLD, registry)
              if pair["class"] == "duplicate" or (pair["class"] == "variant" and pair["score"] >= SAME_TEXT)]
    for a, b in links:
        if a in parent and b in parent:
            parent[find(a)] = find(b)
    return len({find(node) for node in parent})


# --- gaps ------------------------------------------------------------------


def _count_gaps(cases, registry, dimensions):
    names = [dimension["name"] for dimension in dimensions["dimensions"]]
    values_of = {d["name"]: [value["id"] for value in d["values"]] for d in dimensions["dimensions"]}
    behaviour = next(d for d in dimensions["dimensions"] if d["role"] == "behaviour")
    negative_ids = {value["id"] for value in behaviour["values"] if value.get("negative")}
    excluded = [entry["cell"] for entry in dimensions.get("excluded", [])]

    # tagged: per case, one dict {dimension: known value} for each situation.
    missing, unknown, tagged = [], [], []
    for case in cases:
        tags = registry.get(case["id"], {}).get("tags", {})
        missing += [{"id": case["id"], "dimension": name} for name in names if name not in tags]
        for name, value in tags.items():
            if name not in values_of:
                unknown.append({"id": case["id"], "dimension": name, "value": None})
                continue
            for bad in dict.fromkeys(value if isinstance(value, list) else [value]):
                if bad not in values_of[name]:
                    unknown.append({"id": case["id"], "dimension": name, "value": bad})
        situations = []
        for i in range(max([len(value) for value in tags.values() if isinstance(value, list)], default=1)):
            situation = {}
            for name in names:
                value = tags.get(name)
                if isinstance(value, list):
                    value = value[i] if i < len(value) else None
                if value in values_of[name]:
                    situation[name] = value
            situations.append(situation)
        tagged.append(situations)

    per_value = {
        name: {value: sum(any(s.get(name) == value for s in situations) for situations in tagged)
               for value in values_of[name]}
        for name in names
    }
    tables = []
    for a, b in combinations(names, 2):
        counts = {va: {vb: 0 for vb in values_of[b]} for va in values_of[a]}
        for situations in tagged:
            for va, vb in dict.fromkeys((s[a], s[b]) for s in situations if a in s and b in s):
                counts[va][vb] += 1
        cells = list(product(values_of[a], values_of[b]))
        out = [[va, vb] for va, vb in cells if {a: va, b: vb} in excluded]
        tables.append({
            "dimensions": [a, b],
            "counts": counts,
            "excluded": out,
            "empty": [[va, vb] for va, vb in cells if counts[va][vb] == 0 and [va, vb] not in out],
            "single": [[va, vb] for va, vb in cells if counts[va][vb] == 1 and [va, vb] not in out],
        })
    name = behaviour["name"]
    with_behaviour = [values for values in ([s[name] for s in situations if name in s] for situations in tagged)
                      if values]
    negative = sum(any(value in negative_ids for value in values) for values in with_behaviour)
    return {
        "cases": len(cases),
        "per_value": per_value,
        "tables": tables,
        "negative": {
            "count": negative,
            "of": len(with_behaviour),
            "share": negative / len(with_behaviour) if with_behaviour else None,
        },
        "missing_tags": missing,
        "unknown_tags": unknown,
    }


def gaps(cases, registry, dimensions):
    """Count coverage of the dimensions, for the real set and with staged cases.

    Tags are read from the registry and never guessed. A tag may be one value
    id or a list. A list means the case holds several situations: entry i of
    each list describes situation i, and a single value applies to every
    situation. The case counts once under each of its values, and in a pair
    table once in the cell of each situation, never in a combination of
    values from two different situations.

    Args:
        cases: list of all case dicts, staged ones included.
        registry: dict from load_registry.
        dimensions: dict from load_dimensions (not None).

    Returns:
        {"now": counts, "after": counts, "staged": int} where "now" covers the
        cases with staged false, "after" covers all cases, "staged" is the
        number of staged cases, and counts is
            {"cases": int,
             "per_value": {dimension: {value id: cases}},
             "tables": [one per pair of dimensions, in file order:
                 {"dimensions": [a, b],
                  "counts": {value of a: {value of b: cases}},
                  "excluded": [[value of a, value of b], ...],
                  "empty": [[value of a, value of b], ...],
                  "single": [[value of a, value of b], ...]}],
             "negative": {"count": int, "of": int, "share": float | None},
             "missing_tags": [{"id", "dimension"}, ...],
             "unknown_tags": [{"id", "dimension", "value"}, ...]}
        "empty" and "single" are the cells with no case and with one case,
        without the excluded cells; cases in an excluded cell are still
        counted in "counts". "negative" counts the cases with at least one
        negative behaviour value among the "of" cases that have a known
        behaviour value; "share" is None when "of" is 0. "missing_tags" lists
        each case and dimension with no tag (a case with no registry row is
        missing all of them). "unknown_tags" lists tag values that are not in
        the dimension, and tags for a dimension that does not exist (with
        "value" None). Unknown values are not counted anywhere, and a case
        without a known value for a dimension is left out of its tables.
    """
    real = [case for case in cases if not case["staged"]]
    return {
        "now": _count_gaps(real, registry, dimensions),
        "after": _count_gaps(cases, registry, dimensions),
        "staged": len(cases) - len(real),
    }


# --- summaries -------------------------------------------------------------


def is_person(name):
    """True when a confirmed_by value names a person.

    False for None, a value with no letters, the value "ai" on its own, and
    any value with a word from NOT_A_PERSON, such as "Claude Fable 5.2",
    "GPT-4o" or "the model". Words are runs of letters, compared in lower
    case, so "Ai Weiwei" and "Abbot" are people.
    """
    words = re.findall(r"[^\W\d_]+", (name or "").lower())
    return bool(words) and words != ["ai"] and not any(word in NOT_A_PERSON for word in words)


def summary(cases, registry):
    """Summarise the cases by status, origin and category.

    Args:
        cases: list of all case dicts, staged ones included.
        registry: dict from load_registry.

    Returns:
        {"cases": number of unstaged cases,
         "staged": number of staged cases,
         "by_status": {status: cases}, all four statuses present; "rejected"
             is the number of registry rows with that status, because
             rejected cases have no file and are never exported,
         "by_origin": {origin: cases}, all four origins present,
         "unregistered": [ids of cases with no registry row],
         "confirmed": unstaged cases with status "confirmed" and a
             confirmed_by that names a person (see is_person),
         "confirmed_share": confirmed / cases, None when there are no cases,
         "by_category": {category: unstaged cases},
         "by_category_staged": {category: staged cases},
         "single_categories": [categories with exactly one unstaged case]}
        by_status and by_origin count every exported case that has a registry
        row, staged ones included. Cases with a null category are counted under
        the key "" (NO_CATEGORY), which is never listed in single_categories.
    """
    by_status = dict.fromkeys(STATUSES, 0)
    by_origin = dict.fromkeys(ORIGINS, 0)
    by_category, by_category_staged, unregistered = {}, {}, []
    real = confirmed = 0
    for case in cases:
        row = registry.get(case["id"])
        category = case["category"] or NO_CATEGORY
        target = by_category_staged if case["staged"] else by_category
        target[category] = target.get(category, 0) + 1
        real += not case["staged"]
        if row is None:
            unregistered.append(case["id"])
            continue
        if row["status"] != "rejected":
            by_status[row["status"]] += 1
        by_origin[row["origin"]] += 1
        if not case["staged"] and row["status"] == "confirmed" and is_person(row["confirmed_by"]):
            confirmed += 1
    by_status["rejected"] = sum(row["status"] == "rejected" for row in registry.values())
    return {
        "cases": real,
        "staged": len(cases) - real,
        "by_status": by_status,
        "by_origin": by_origin,
        "unregistered": unregistered,
        "confirmed": confirmed,
        "confirmed_share": confirmed / real if real else None,
        "by_category": by_category,
        "by_category_staged": by_category_staged,
        "single_categories": [c for c, count in by_category.items() if count == 1 and c != NO_CATEGORY],
    }


# --- precision -------------------------------------------------------------


def _upper_tail(n, start, p):
    """P(X >= start) for X ~ Binomial(n, p)."""
    if start <= 0:
        return 1.0
    if start > n:
        return 0.0
    if p <= 0.0:
        return 0.0
    if p >= 1.0:
        return 1.0
    log_p, log_q = math.log(p), math.log(1 - p)
    total = 0.0
    for k in range(start, n + 1):
        term = math.exp(
            math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1) + k * log_p + (n - k) * log_q
        )
        total += term
        if term < 1e-15 and k > n * p:
            break
    return min(total, 1.0)


@lru_cache(maxsize=None)
def _critical_value(d, alpha):
    """Smallest c with 2 * P(Binomial(d, 0.5) >= c) <= alpha, or d + 1 if none."""
    tail, c = 0.0, d + 1
    for k in range(d, -1, -1):
        tail += math.exp(math.lgamma(d + 1) - math.lgamma(k + 1) - math.lgamma(d - k + 1) - d * math.log(2))
        if 2 * tail > alpha:
            break
        c = k
    return c


def mcnemar_power(n, delta, discordant=0.2, alpha=0.05):
    """Power of the exact two-sided McNemar test on n paired cases.

    Args:
        n: number of independent cases, each run on both versions.
        delta: true difference in pass rate between the versions, 0..discordant.
        discordant: share of cases on which the two versions disagree.
        alpha: two-sided significance level.

    Returns:
        float in 0..1: the probability that the test rejects "no difference".
        Computed exactly for n up to a few thousand; discordant counts further
        than eight standard deviations from their mean are left out.
    """
    if n <= 0:
        return 0.0
    better = (discordant + delta) / (2 * discordant)  # P(new version wins | they disagree)
    spread = 8 * math.sqrt(n * discordant * (1 - discordant)) + 1
    low = max(0, int(n * discordant - spread))
    high = min(n, int(n * discordant + spread) + 1)
    power = 0.0
    for d in range(low, high + 1):
        c = _critical_value(d, alpha)
        if c > d:
            continue
        weight = _upper_tail(n, d, discordant) - _upper_tail(n, d + 1, discordant)
        power += weight * (_upper_tail(d, c, better) + _upper_tail(d, c, 1 - better))
    return min(power, 1.0)


def detectable_difference(n, discordant=0.2, power=0.8, alpha=0.05):
    """Smallest paired difference in pass rate that n independent cases can detect.

    The answer is found by bisection on the exact power of the two-sided
    exact McNemar test (mcnemar_power), not from a closed formula. It assumes
    the two versions disagree on a fixed share of the cases.

    Args:
        n: number of independent cases, each run on both versions.
        discordant: share of cases on which the two versions disagree, 0..1.
            The difference cannot be larger than this share.
        power: wanted probability of detecting the difference.
        alpha: two-sided significance level.

    Returns:
        float: the difference as a share (0.15 means 15 points), accurate to
        0.00001, or None when even the largest possible difference
        (every disagreement goes the same way) is detected less often than
        power, which happens for small n.

    Raises:
        ValueError: discordant is not in (0, 1], or power or alpha is not in (0, 1).
    """
    if not 0 < discordant <= 1 or not 0 < power < 1 or not 0 < alpha < 1:
        raise ValueError("discordant must be in (0, 1], power and alpha in (0, 1)")
    if n <= 0 or mcnemar_power(n, discordant, discordant, alpha) < power:
        return None
    low, high = 0.0, discordant
    while high - low > 0.00001:
        middle = (low + high) / 2
        if mcnemar_power(n, middle, discordant, alpha) < power:
            low = middle
        else:
            high = middle
    return high


def wilson_interval(successes, n, alpha=0.05):
    """Wilson score interval for a proportion.

    Args:
        successes: number of passes.
        n: number of trials.
        alpha: 1 minus the confidence level (0.05 gives a 95% interval).

    Returns:
        (low, high) as floats in 0..1; (0.0, 1.0) when n is 0.
    """
    if n <= 0:
        return (0.0, 1.0)
    z = NormalDist().inv_cdf(1 - alpha / 2)
    share = successes / n
    centre = share + z * z / (2 * n)
    half = z * math.sqrt(share * (1 - share) / n + z * z / (4 * n * n))
    scale = 1 + z * z / n
    return (max(0.0, (centre - half) / scale), min(1.0, (centre + half) / scale))


def declared_pairs(registry):
    """Every pair the registry declares, as a list of {"a", "b", "kind"} sorted by id."""
    return [{"a": a, "b": b, "kind": kind}
            for (a, b), kind in sorted((tuple(sorted(key)), kind) for key, kind in _declared(registry).items())]


def load_sources(dir):
    """Texts that expected results are derived from, or None.

    Runs "<dir>/adapter.py sources" in the project root. The command is
    optional: an adapter that does not know it exits non-zero, and this
    returns None. Otherwise returns a list of {"id", "text"}.
    """
    dir = Path(dir).resolve()
    done = subprocess.run([sys.executable, str(dir / "adapter.py"), "sources"], cwd=dir.parent,
                          capture_output=True)
    if done.returncode != 0:
        return None
    sources = []
    try:
        for number, line in enumerate(done.stdout.decode("utf-8").splitlines(), 1):
            if line.strip():
                row = json.loads(line)
                sources.append({"id": str(row["id"]), "text": str(row["text"])})
    except (UnicodeDecodeError, ValueError, KeyError, TypeError):
        raise CaseError(f"adapter.py sources: line {number} is not a JSON object with 'id' and 'text'") from None
    return sources


def _squash(text):
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def missing_quotes(text, haystacks, min_words=4):
    """Quoted passages in text (in straight or curly double quotes, at least
    min_words words) that occur in none of the haystacks. Whitespace and case
    are ignored; a quote cut with "..." or "…" is checked piece by piece."""
    hay = [_squash(h) for h in haystacks]
    missing = []
    for quote in re.findall(r'"([^"]+)"|“([^”]+)”', text or ""):
        quote = quote[0] or quote[1]
        if len(quote.split()) < min_words:
            continue
        pieces = [_squash(piece) for piece in re.split(r"\.\.\.|…", quote)]
        pieces = [piece.strip(" .,;:") for piece in pieces if len(piece.split()) >= 2]
        if any(not any(piece in h for h in hay) for piece in pieces):
            missing.append(quote)
    return missing
