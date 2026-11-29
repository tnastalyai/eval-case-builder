#!/usr/bin/env python3
"""Write report.html and report.json for one project's evaluation cases.

Usage:
    python3 report.py <dir> [--prompt FILE ...] [--threshold 0.5]

<dir> is the project's .eval-cases folder. All numbers come from caselib.py.
The HTML is rendered only from the dict that is saved as report.json, so the
two files always agree. Standard library only, no network, no model calls.
"""

import argparse
import json
import sys
from html import escape
from pathlib import Path

sys.dont_write_bytecode = True
import caselib  # noqa: E402

DISCORDANT = 0.2  # assumed share of cases on which two versions disagree
POWER = 0.8
ALPHA = 0.05
INPUT_WIDTH = 160  # characters of a case input shown in the list
NEEDED_LIMIT = 2000  # stop looking for the smallest usable set size here
SIMILAR_ORDER = ("conflict", "duplicate", "variant")


# --- data --------------------------------------------------------------------


def one_line(text, width=INPUT_WIDTH):
    """Collapse whitespace and cut the text to width characters."""
    text = " ".join(text.split())
    return text if len(text) <= width else text[:width - 1].rstrip() + "…"


def is_hypothesis(basis):
    """True when the basis holds neither "observed failures" nor "real data"."""
    return not any(entry in caselib.REAL_BASIS for entry in basis)


def behaviour_of(dimensions):
    return next(d for d in dimensions["dimensions"] if d["role"] == "behaviour")


def group_cases(cases, registry, dimensions):
    """Split the cases into the sections of the list.

    Sections are the project's categories. When no case has a category and
    dimensions exist, sections are the values of the behaviour dimension.
    """
    has_category = any(case["category"] for case in cases)
    by = "category" if has_category or dimensions is None else "behaviour"
    groups = {}
    for case in cases:
        row = registry.get(case["id"])
        if by == "category":
            name = case["category"] or ""
        else:
            value = (row or {}).get("tags", {}).get(behaviour_of(dimensions)["name"], "")
            name = value[0] if isinstance(value, list) else value
        group = groups.setdefault(name, {"name": name, "cases": 0, "staged": 0, "rows": []})
        group["staged" if case["staged"] else "cases"] += 1
        group["rows"].append({
            "id": case["id"],
            "input": one_line(case["input"]),
            "expected": one_line(case["expected"]),
            "status": row["status"] if row else None,
            "origin": row["origin"] if row else None,
            "staged": case["staged"],
            "note": row["note"] if row else "",
        })
    ordered = sorted(groups.values(), key=lambda group: (group["name"] == "", group["name"]))
    for group in ordered:
        group["single"] = group["cases"] == 1 and group["name"] != ""
    return by, ordered


def detectable(n):
    """The detectable difference for n independent cases, or the size needed."""
    difference = caselib.detectable_difference(n, DISCORDANT, POWER, ALPHA)
    needed = None
    if difference is None:
        for size in range(max(n, 0) + 1, NEEDED_LIMIT + 1):
            if caselib.mcnemar_power(size, DISCORDANT, DISCORDANT, ALPHA) >= POWER:
                needed = size
                break
    return {"cases": n, "difference": difference, "cases_needed": needed}


def build(dir, prompt_paths=(), threshold=caselib.THRESHOLD):
    """Compute everything the report shows.

    Args:
        dir: path of the .eval-cases folder.
        prompt_paths: prompt files to compare the case inputs with.
        threshold: lowest similarity score that is listed. The number of
            independent cases does not depend on it.

    Returns:
        dict that is saved as report.json and rendered by render().

    Raises:
        caselib.CaseError: malformed adapter output, registry or dimensions,
            or a prompt file that cannot be read.
    """
    cases = caselib.load_cases(dir)
    registry = caselib.load_registry(dir)
    known = {case["id"] for case in cases}
    dimensions = caselib.load_dimensions(dir)
    prompts = [caselib.read_text(path, "prompt file") for path in prompt_paths]
    real = [case for case in cases if not case["staged"]]

    summary = caselib.summary(cases, registry)
    pairs = caselib.similar_pairs(cases, threshold, registry=registry)
    reuse = caselib.prompt_reuse(cases, prompts)
    for entry in reuse:
        entry["prompt"] = str(prompt_paths[entry["prompt"]])
    gaps = caselib.gaps(cases, registry, dimensions) if dimensions else None
    by, groups = group_cases(cases, registry, dimensions)
    now = caselib.independent_count(real, registry)
    after = caselib.independent_count(cases, registry)

    notices = []
    if dimensions is None:
        notices.append("Gaps are not counted yet: there is no dimensions.json.")
    else:
        if not (dimensions["approved_by"] or "").strip():
            notices.append("The dimensions are not approved yet: approved_by is empty in dimensions.json.")
        if is_hypothesis(dimensions["basis"]):
            notices.append("The dimensions are hypotheses: their basis includes neither "
                           "observed failures nor real data.")
        if not (dimensions["tags_checked_by"] or "").strip():
            notices.append("Gap counts rest on unchecked tags: nobody is recorded in tags_checked_by.")
    if summary["unregistered"]:
        notices.append(f"{len(summary['unregistered'])} cases have no registry row: "
                       + ", ".join(summary["unregistered"]) + ".")

    info = None
    if dimensions:
        info = {
            "feature": dimensions.get("feature"),
            "names": [d["name"] for d in dimensions["dimensions"]],
            "behaviour": behaviour_of(dimensions)["name"],
            "basis": dimensions["basis"],
            "hypotheses": is_hypothesis(dimensions["basis"]),
            "tags_checked_by": dimensions["tags_checked_by"],
            "excluded": dimensions["excluded"],
        }
    expected = {case["id"]: one_line(case["expected"]) for case in cases}
    for pair in pairs:
        pair["expected_a"], pair["expected_b"] = expected[pair["a"]], expected[pair["b"]]
    return {
        "threshold": threshold,
        "merge": {"duplicate": caselib.THRESHOLD, "variant": caselib.SAME_TEXT},
        "summary": summary,
        "categories": len([name for name in summary["by_category"] if name != caselib.NO_CATEGORY]),
        "notices": notices,
        "dimensions": info,
        "grouped_by": by,
        "groups": groups,
        "gaps": gaps,
        "similar": {
            "pairs": pairs,
            "declared": [
                {**pair, "score": next((p["score"] for p in pairs
                                        if {p["a"], p["b"]} == {pair["a"], pair["b"]}), None)}
                for pair in caselib.declared_pairs(registry)
                if pair["a"] in known and pair["b"] in known],
            "counts": {name: sum(pair["class"] == name for pair in pairs)
                       for name in SIMILAR_ORDER + ("declared",)},
        },
        "prompts": [str(path) for path in prompt_paths],
        "prompt_reuse": reuse,
        "independent": {"now": now, "after": after},
        "detectable": {
            "discordant": DISCORDANT, "power": POWER, "alpha": ALPHA,
            "now": detectable(now),
            "after": detectable(after) if after != now else None,
        },
    }


# --- HTML --------------------------------------------------------------------

CSS = """
:root { --bg: #ffffff; --fg: #1c1e21; --muted: #5d646d; --line: #d9dde2;
  --soft: #f4f5f7; --warn: #8a4b00; --warn-bg: #fdf3e1; --bad: #9b1c1c; --bad-bg: #fdeaea; }
@media screen and (prefers-color-scheme: dark) {
  :root { --bg: #16181b; --fg: #e4e6e9; --muted: #9aa2ac; --line: #353a41;
    --soft: #1f2226; --warn: #f0b765; --warn-bg: #33270f; --bad: #f39a9a; --bad-bg: #3a1a1a; } }
* { box-sizing: border-box; }
body { margin: 0; padding: 24px 16px 48px; background: var(--bg); color: var(--fg);
  overflow-wrap: anywhere;
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 1120px; margin: 0 auto; }
h1 { font-size: 22px; margin: 0 0 8px; }
h2 { font-size: 18px; margin: 40px 0 8px; padding-top: 16px; border-top: 1px solid var(--line); }
h3 { font-size: 15px; margin: 24px 0 6px; }
p, ul { margin: 6px 0; }
ul { padding-left: 20px; }
.muted { color: var(--muted); }
.notice { margin: 6px 0; padding: 6px 10px; border-left: 3px solid var(--warn);
  background: var(--warn-bg); color: var(--warn); }
.scroll { overflow-x: auto; margin: 6px 0 12px; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
table.small { width: auto; }
th, td { text-align: left; vertical-align: top; padding: 5px 10px 5px 0;
  border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
table.small th, table.small td { padding: 5px 14px 5px 8px; overflow-wrap: normal; }
th { color: var(--muted); font-weight: 600; }
.id { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13px;
  overflow-wrap: break-word; }
table.cases, table.overview { table-layout: fixed; min-width: 640px; }
table.cases td, table.cases th { padding: 8px 16px 8px 0; }
table.overview td { border-bottom: 0; padding: 3px 12px 3px 0; }
a { color: inherit; }
.bar { display: block; height: 10px; margin-top: 6px; border-radius: 2px; background: var(--muted); }
.tiles { display: flex; flex-wrap: wrap; gap: 10px; margin: 12px 0; }
.tile { flex: 1 1 150px; padding: 10px 12px; border: 1px solid var(--line); border-radius: 6px; }
.tile b { display: block; font-size: 24px; line-height: 1.2; }
.tile span { color: var(--muted); font-size: 13px; }
.pill { font-size: 12px; font-weight: 600; padding: 1px 7px; border-radius: 10px;
  border: 1px solid var(--line); background: var(--soft); white-space: nowrap; }
.good { background: var(--soft); color: var(--fg); }
.mark { font-size: 12px; padding: 1px 6px; border-radius: 3px; background: var(--warn-bg);
  color: var(--warn); white-space: nowrap; }
.bad { background: var(--bad-bg); color: var(--bad); }
td.empty { background: var(--bad-bg); color: var(--bad); font-weight: 600; }
td.excluded { color: var(--muted); background: var(--soft); }
tr.staged td { background: var(--soft); }
.note { display: block; color: var(--muted); font-size: 13px; }
@media print { body { padding: 0; font-size: 12px; } .scroll { overflow: visible; }
  h2 { break-after: avoid; } tr { break-inside: avoid; } }
"""


def percent(share):
    return "n/a" if share is None else f"{share * 100:.0f}%"


def plural(count, word, many=None):
    return f"{count} {word}" if count == 1 else f"{count} {many or word + 's'}"


def table(head, rows, small=False):
    """An HTML table in its own scrolling container. Cells are already HTML."""
    out = ['<div class="scroll"><table class="small">' if small else '<div class="scroll"><table>']
    out.append("<tr>" + "".join(f"<th>{cell}</th>" for cell in head) + "</tr>")
    out.extend(rows)
    out.append("</table></div>")
    return "".join(out)


def bullets(items):
    return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


def tile(value, label):
    return f'<div class="tile"><b>{value}</b><span>{label}</span></div>'


def render_header(data):
    summary = data["summary"]
    out = ["<h1>Evaluation cases"]
    if data["dimensions"] and data["dimensions"]["feature"]:
        out.append(": " + escape(str(data["dimensions"]["feature"])))
    out.append("</h1>")
    tiles = [
        tile(summary["cases"], "cases" if summary["cases"] != 1 else "case"),
        tile(data["categories"], "categories" if data["categories"] != 1 else "category"),
        tile(data["independent"]["now"], "independent"),
        tile(f"{summary['confirmed']} of {summary['cases']}",
             f"confirmed by a person ({percent(summary['confirmed_share'])})"),
    ]
    if data["gaps"]:
        negative = data["gaps"]["now"]["negative"]
        tiles.append(tile(f"{negative['count']} of {negative['of']}",
                          f"where the right result is to not answer ({percent(negative['share'])})"))
    out.append('<div class="tiles">' + "".join(tiles) + "</div>")
    extra = []
    if summary["staged"]:
        extra.append(plural(summary["staged"], "proposed case") + " in staging, not counted above")
    status = summary["by_status"]
    extra.append(f"Status: {status['existing']} existing, {status['confirmed']} confirmed, "
                 f"{status['proposed']} proposed, {status['rejected']} rejected")
    extra.append("origin: " + ", ".join(f"{count} {escape(name)}" for name, count in summary["by_origin"].items()))
    out.append('<p class="muted">' + "; ".join(extra) + ".</p>")
    out.extend(f'<p class="notice">{escape(notice)}</p>' for notice in data["notices"])
    return "".join(out)


def group_title(data, group):
    if group["name"]:
        return escape(group["name"])
    return "No category" if data["grouped_by"] == "category" else "Not tagged"


def render_overview(data):
    """One row per category with a bar, linking to its section."""
    if not data["groups"]:
        return ""
    most = max(group["cases"] + group["staged"] for group in data["groups"]) or 1
    rows = []
    for number, group in enumerate(data["groups"]):
        count = plural(group["cases"], "case")
        if group["staged"]:
            count += f" + {group['staged']} proposed"
        if group["single"]:
            count += ' <span class="mark">only one case</span>'
        width = round(100 * (group["cases"] + group["staged"]) / most)
        rows.append(f'<tr><td><a href="#group-{number}">{group_title(data, group)}</a></td>'
                    f'<td><span class="bar" style="width:{width}%"></span></td><td>{count}</td></tr>')
    return ('<div class="scroll"><table class="overview"><colgroup><col style="width:34%">'
            '<col style="width:36%"><col style="width:30%"></colgroup>' + "".join(rows) + "</table></div>")


def expected_cell(text):
    """Show a short leading label ("ok: ...") as a pill in front of the rest."""
    label, colon, rest = text.partition(": ")
    if colon and len(label) <= 24 and " " not in label:
        return f'<span class="pill">{escape(label)}</span> {escape(rest)}'
    return escape(text)


def render_cases(data):
    out = ["<h2>Cases by category</h2>"]
    if not data["groups"]:
        out.append("<p>There are no cases yet.</p>")
    if data["grouped_by"] == "behaviour":
        out.append('<p class="muted">The project has no categories, so cases are grouped by '
                   "expected behaviour.</p>")
    out.append(render_overview(data))
    for number, group in enumerate(data["groups"]):
        heading = (f'<h3 id="group-{number}">{group_title(data, group)} '
                   f"<span class=\"muted\">({plural(group['cases'], 'case')}")
        if group["staged"]:
            heading += f", {group['staged']} proposed"
        heading += ")</span>"
        if group["single"]:
            heading += ' <span class="mark">only one case</span>'
        out.append(heading + "</h3>")
        rows = []
        for row in group["rows"]:
            marks = []
            if not row["status"]:
                marks.append('<span class="mark bad">no registry row</span>')
            elif row["staged"]:
                marks.append('<span class="mark">proposed, in staging</span>')
            elif row["status"] != "existing":
                marks.append(f'<span class="mark {"good" if row["status"] == "confirmed" else ""}">'
                             + escape(row["status"]) + "</span>")
            if row["origin"] and row["origin"] != "unknown":
                marks.append('<span class="muted">origin: ' + escape(row["origin"]) + "</span>")
            ident = '<span class="id">' + escape(row["id"]) + "</span>"
            if marks:
                ident += '<span class="note">' + " ".join(marks) + "</span>"
            text = escape(row["input"])
            if row["staged"] and row["note"]:
                text += '<span class="note">Written for: ' + escape(row["note"]) + "</span>"
            cells = f"<td>{ident}</td><td>{text}</td><td>{expected_cell(row['expected'])}</td>"
            rows.append(('<tr class="staged">' if row["staged"] else "<tr>") + cells + "</tr>")
        out.append('<div class="scroll"><table class="cases"><colgroup><col style="width:24%">'
                   '<col style="width:40%"><col style="width:36%"></colgroup>'
                   "<tr><th>Case</th><th>Input</th><th>Expected</th></tr>" + "".join(rows) + "</table></div>")
    return "".join(out)


def cell_words(names, cell):
    return (f"{escape(names[0])} is <b>{escape(cell[0])}</b> and "
            f"{escape(names[1])} is <b>{escape(cell[1])}</b>")


def render_gaps(data):
    out = ["<h2>Gaps</h2>"]
    gaps = data["gaps"]
    if gaps is None:
        out.append("<p>Gaps are not counted yet. Coverage is counted on dimensions the user has "
                   "approved, and this project has no dimensions.json.</p>")
        return "".join(out)
    now, after = gaps["now"], gaps["after"]
    staged = gaps["staged"]
    intro = "Each table counts the cases of the real set for one pair of dimensions."
    if staged:
        intro += (f" Where {plural(staged, 'proposed case')} would change a count, the count after "
                  "confirmation follows an arrow.")
    out.append(f"<p>{intro}</p>")
    for name, values in now["per_value"].items():
        counts = ", ".join(f"{escape(value)} {count}" for value, count in values.items())
        out.append(f'<p class="muted">Cases per value of {escape(name)}: {counts}.</p>')
    reasons = {}
    for entry in data["dimensions"]["excluded"]:
        reasons[tuple(sorted(entry["cell"].items()))] = entry["reason"]
    empty_lines, single_lines, excluded_lines = [], [], []
    for index, grid in enumerate(now["tables"]):
        a, b = grid["dimensions"]
        later = after["tables"][index]["counts"]
        columns = list(next(iter(grid["counts"].values())))
        rows = []
        for va, row in grid["counts"].items():
            cells = [f"<th>{escape(va)}</th>"]
            for vb in columns:
                count = row[vb]
                change = f" → {later[va][vb]}" if later[va][vb] != count else ""
                if [va, vb] in grid["excluded"]:
                    cells.append(f'<td class="excluded">{count}{change} excluded</td>')
                elif count == 0:
                    cells.append(f'<td class="empty">0 empty{change}</td>')
                else:
                    cells.append(f"<td>{count}{change}</td>")
            rows.append("<tr>" + "".join(cells) + "</tr>")
        out.append(f"<h3>{escape(a)} by {escape(b)}</h3>")
        out.append(table([f"{escape(a)} \\ {escape(b)}"] + [escape(vb) for vb in columns], rows, small=True))
        for cell in grid["empty"]:
            line = "No case where " + cell_words(grid["dimensions"], cell)
            if later[cell[0]][cell[1]]:
                line += " (a proposed case in staging covers it)"
            empty_lines.append(line + ".")
        single_lines.extend("One case where " + cell_words(grid["dimensions"], cell) + "."
                            for cell in grid["single"])
        for cell in grid["excluded"]:
            reason = reasons.get(tuple(sorted(zip(grid["dimensions"], cell))), "")
            excluded_lines.append(cell_words(grid["dimensions"], cell) + ": " + escape(reason))
    out.append("<h3>Empty combinations</h3>")
    out.append(bullets(empty_lines) if empty_lines else "<p>None.</p>")
    if single_lines:
        out.append("<h3>Combinations with one case</h3>" + bullets(single_lines))
    if excluded_lines:
        out.append("<h3>Excluded combinations</h3>" + bullets(excluded_lines))
    missing = [f"{escape(entry['id'])}: no tag for {escape(entry['dimension'])}"
               for entry in after["missing_tags"]]
    if missing:
        out.append("<h3>Cases with missing tags</h3><p>These cases are left out of the tables "
                   "for that dimension. Tags are never guessed.</p>" + bullets(missing))
    unknown = []
    for entry in after["unknown_tags"]:
        if entry["value"] is None:
            unknown.append(f"{escape(entry['id'])}: tag for unknown dimension {escape(entry['dimension'])}")
        else:
            unknown.append(f"{escape(entry['id'])}: {escape(entry['dimension'])} has unknown value "
                           f"{escape(entry['value'])}")
    if unknown:
        out.append("<h3>Tags not in dimensions.json</h3><p>These tags are not counted.</p>" + bullets(unknown))
    return "".join(out)


def pair_table(pairs, with_expected=False, with_kind=False):
    rows = []
    for pair in pairs:
        a, b = escape(pair["a"]), escape(pair["b"])
        if with_expected:
            a += '<span class="note">' + escape(pair["expected_a"]) + "</span>"
            b += '<span class="note">' + escape(pair["expected_b"]) + "</span>"
        score = "below threshold" if pair["score"] is None else f'{pair["score"]:.2f}'
        cells = f'<td class="id">{a}</td><td class="id">{b}</td><td>{score}</td>'
        if with_kind:
            cells += "<td>" + escape(pair["kind"] or "") + "</td>"
        rows.append(f"<tr>{cells}</tr>")
    return table(["Case", "Case", "Score"] + (["Kind"] if with_kind else []), rows, small=True)


def render_similar(data):
    pairs = data["similar"]["pairs"]
    out = ["<h2>Similar cases</h2>"]
    out.append(f'<p class="muted">Similarity is the share of three-word sequences that two inputs '
               f"have in common (1.00 is identical text); pairs scoring {data['threshold']:.2f} or "
               "more are listed. Paraphrases are not caught by this measure, an input of one or two "
               "words matches only an input with the same words, and text written without spaces "
               "between words is not compared word by word.</p>")
    sections = (
        ("conflict", "Conflicts", "Similar input, same input fields, different expected result. "
                                  "One of the two labels is wrong."),
        ("duplicate", "Duplicates",
         "Similar input, same input fields, same expected result. A pair scoring "
         f"{data['merge']['duplicate']:.2f} or more counts as one independent case."),
        ("variant", "Undeclared variants",
         "Similar input with different input fields, not recorded as a pair in the registry. "
         f"A pair scoring {data['merge']['variant']:.2f} or more repeats the same text and counts as one "
         "independent case. A pair below that counts as two: decide whether it is a deliberate pair "
         "and record it in the registry."),
    )
    for name, title, text in sections:
        found = [pair for pair in pairs if pair["class"] == name]
        out.append(f"<h3>{title} ({len(found)})</h3>")
        if found:
            out.append(f"<p>{text}</p>" + pair_table(found, with_expected=name == "conflict"))
        else:
            out.append('<p class="muted">None found.</p>')
    reuse = data["prompt_reuse"]
    out.append(f"<h3>Prompt examples reused as cases ({len(reuse)})</h3>")
    if not data["prompts"]:
        out.append('<p class="muted">Not checked: no prompt file was given (--prompt).</p>')
    elif not reuse:
        out.append('<p class="muted">None found in ' + ", ".join(escape(Path(p).name) for p in data["prompts"]) + ".</p>")
    else:
        out.append("<p>These inputs repeat a long run of words from the prompt, so the feature has "
                   "already seen them.</p>")
        rows = [f'<tr><td class="id">{escape(entry["id"])}</td><td>{escape(Path(entry["prompt"]).name)}</td>'
                f'<td>{entry["words"]}</td><td>{escape(one_line(entry["text"]))}</td></tr>'
                for entry in reuse]
        out.append(table(["Case", "Prompt file", "Words", "Shared text"], rows))
    declared = data["similar"]["declared"]
    if declared:
        out.append(f"<h3>Pairs declared in the registry ({len(declared)})</h3>"
                   '<p class="muted">Recorded in the registry as deliberate: bounding (opposite '
                   "result), variant (one input field changed) or invariant (same result despite a "
                   "change).</p>")
        out.append(pair_table(declared, with_kind=True))
    return "".join(out)


def detectable_sentence(figure, discordant, power):
    cases = plural(figure["cases"], "independent case")
    share, level = percent(discordant), percent(power)
    if figure["difference"] is not None:
        points = figure["difference"] * 100
        return (f"{cases} can detect a difference in pass rate between two versions of about "
                f"{points:.0f} percentage points or more, at {level} power, if the versions disagree "
                f"on {share} of the cases.")
    verb = "is" if figure["cases"] == 1 else "are"
    sentence = (f"{cases} {verb} too few to detect even the largest possible difference in pass rate "
                f"between two versions ({discordant * 100:.0f} percentage points) at {level} power, "
                f"if the versions disagree on {share} of the cases")
    if figure["cases_needed"]:
        sentence += f"; {figure['cases_needed']} are needed"
    return sentence + "."


def render_precision(data):
    figure = data["detectable"]
    independent = data["independent"]
    out = ["<h2>What this set can tell you</h2>"]
    out.append(f"<p><b>{plural(independent['now'], 'independent case')}</b> out of "
               f"{data['summary']['cases']}. Duplicates (score {data['merge']['duplicate']:.2f} or more), "
               "declared variants and undeclared variants with nearly the same text (score "
               f"{data['merge']['variant']:.2f} or more) repeat the same "
               "text, so each group of them counts once. Bounding pairs count as two. The figure "
               "does not depend on the threshold used for the list of similar cases.</p>")
    out.append("<p>" + detectable_sentence(figure["now"], figure["discordant"], figure["power"]) + "</p>")
    if figure["after"]:
        out.append("<p>After the proposed cases are confirmed: "
                   + detectable_sentence(figure["after"], figure["discordant"], figure["power"]) + "</p>")
    out.append(f'<p class="muted">The figure is for an exact McNemar test on paired results '
               f"(two-sided, {percent(figure['alpha'])} level). It assumes the two versions disagree "
               f"on a fixed {percent(figure['discordant'])} of the cases; with a different share the "
               "figure changes.</p>")
    out.append("<p>This is a hand-picked set. It shows whether the feature handles the situations "
               "someone chose to test. Its pass rate is not a measure of quality in production, "
               "so this report shows no quality figure.</p>")
    return "".join(out)


def render(data):
    """Return the report as one self-contained HTML page."""
    body = "".join((render_header(data), render_cases(data), render_gaps(data),
                    render_similar(data), render_precision(data)))
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            "<title>Evaluation cases</title>\n<style>" + CSS + "</style>\n</head>\n<body>\n<main>\n"
            + body + "\n</main>\n</body>\n</html>\n")


# --- command -----------------------------------------------------------------


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write report.html and report.json for a case set.")
    parser.add_argument("dir", help="the project's .eval-cases folder")
    parser.add_argument("--prompt", nargs="+", action="extend", default=[], metavar="FILE",
                        help="prompt files to compare case inputs with")
    parser.add_argument("--threshold", type=float, default=caselib.THRESHOLD,
                        help="lowest similarity score that is listed (default 0.5)")
    args = parser.parse_args(argv)
    if not 0 < args.threshold <= 1:
        print("report.py: --threshold must be above 0 and at most 1", file=sys.stderr)
        return 1
    try:
        data = build(args.dir, args.prompt, args.threshold)
    except caselib.CaseError as error:
        print(f"report.py: {error}", file=sys.stderr)
        return 1
    folder = Path(args.dir)
    (folder / "report.json").write_text(
        json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / "report.html").write_text(render(data), encoding="utf-8")
    print(folder / "report.html")
    return 0


if __name__ == "__main__":
    sys.exit(main())
