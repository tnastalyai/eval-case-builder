# File formats

Everything lives in `.eval-cases/` at the project root. JSON Lines files hold one JSON object per line, UTF-8.

## Contents

- [The adapter](#the-adapter)
- [Case rows](#case-rows)
- [registry.jsonl](#registryjsonl)
- [dimensions.json](#dimensionsjson)
- [Staging folder](#staging-folder)

## The adapter

Case files differ in every project (TOML, YAML, JSONL, pytest parameters, database rows). The bundled scripts read one neutral shape, so each project gets a small adapter that you write once. It is the only project-specific code.

`.eval-cases/adapter.py` supports two commands, and a third that is optional. The bundled scripts call them; you rarely run them by hand.

```bash
python3 .eval-cases/adapter.py export   # prints one case row per line to stdout
python3 .eval-cases/adapter.py check    # exits non-zero if the project cannot load the staged cases
python3 .eval-cases/adapter.py sources  # optional: prints {"id", "text"} per source document
```

Rules:

- `export` prints every case of the real set, then every case in `.eval-cases/staging/` with `"staged": true`.
- `check` loads the staged cases with the project's own loader, schema validation or test collection. Staged cases usually reuse fixtures (documents, images) that live in the real set, so a loader pointed at the staging folder alone will fail. Build a temporary copy of the real set, add the staged files, and load that. If the project has no loader, parse every staged file and report the ones that fail. Do not invent a stricter check than the project has.
- `sources` prints the texts that expected results are derived from (manual pages, records, the spec), one JSON object per line. When it exists, `check.py` verifies that every passage of four or more words quoted in a proposed case's `expected_source` occurs in one of them, in a prompt file or in a case input. Leave the command out when the project has no such texts; an unknown command must exit non-zero.
- Standard library only, unless the project's own parser is needed to read its format. In that case import the project's code.
- Set `sys.dont_write_bytecode = True` before importing project code, so the adapter leaves no `__pycache__` folders in the project.
- Keep it short. Past about 80 lines it is doing too much.

## Case rows

What `export` prints, one per case:

```json
{"id": "hp-a12-code-on-photo",
 "path": "datasets/seed/cases/hp-a12-code-on-photo.toml",
 "input": "Heat pump installed in September. Since yesterday the radiators are cold and the display keeps switching to what is on the photo.",
 "expected": "ok: cause mentions flow; cites service manual p.14 (A12)",
 "input_fields": {"device_model": null, "photos": ["photos/display-a12.png"], "documents": ["velmora-aw90-service-manual"]},
 "expected_fields": {"status": "ok", "causes": ["flow"]},
 "category": "code_on_photo",
 "staged": false}
```

| Key | Meaning |
|---|---|
| `id` | Unique within the project. Use the project's own id if it has one, otherwise the file path. |
| `path` | Path from the project root to the file that holds the case. |
| `input` | The text that varies from case to case and reaches the model: the user message, the question, the report. Similarity between cases is computed on this. |
| `expected` | One line a person can read: what a correct result looks like. Summarise structured expectations. If the line starts with a short label and a colon (`ok: cause mentions flow`), the report shows the label as a tag in front of the rest, so use that form only for the main status or class. |
| `input_fields` | Other per-case values that change what the model sees: a device model, a language, attached documents or images. Flat: strings, numbers and lists of strings. Export what the model sees, not how much of it: the image paths and the record ids (with a digest of the record when ids repeat with other text), not their counts. Two cases with the same text and different photos must differ here. Sort lists whose order means nothing, because lists are compared in order. |
| `expected_fields` | Per-case values that state the expected result in machine-readable form: a status, a label, a class, the expected cause. Flat. Include everything that makes one expected result differ from another, or two contradicting labels look like a duplicate. |
| `category` | The project's own grouping of the case, or `null`. Do not invent one from another field; without categories the report groups cases by expected behaviour once dimensions exist. Used to group the report. |
| `staged` | `true` for cases in `.eval-cases/staging/`. |

The split between `input_fields` and `expected_fields` is what lets the scripts tell three situations apart when two cases have similar `input`:

- same input fields, same expected fields: a **duplicate**;
- different input fields: a **variant** (the same text tested under a different condition);
- same input fields, different expected fields: a **conflict**. One of the two labels is wrong.

## registry.jsonl

One row per case, including proposed and rejected ones. This is the only place where status and provenance are stored.

```json
{"id": "hp-unknown-code-on-photo",
 "status": "existing",
 "origin": "model",
 "tags": {"expected": "abstain", "evidence": "none"},
 "pairs": [{"id": "hp-a12-code-on-photo", "kind": "bounding"}],
 "expected_source": null,
 "confirmed_by": null,
 "confirmed_on": null,
 "note": ""}
```

| Key | Values | Meaning |
|---|---|---|
| `status` | `existing`, `proposed`, `confirmed`, `rejected` | `existing`: in the set before this skill ran. `proposed`: in staging. `confirmed`: a person confirmed the expected result and its source. |
| `origin` | `human`, `model`, `production`, `unknown` | Who or what wrote the case. `production` means the input is a real one. |
| `tags` | per dimension, one value id or a list of them | The cells this case sits in. Empty until `dimensions.json` exists. Once it exists, a proposed or confirmed case needs a tag for every dimension. Use a list only when the case really contains two situations at once (a report with two problems, each with different evidence). Entry 1 of every list then describes the first situation, entry 2 the second, so all lists of one case have the same length; a single value applies to every situation. `{"evidence": ["manual", "none"], "fault": ["code", "symptom"]}` counts in the cells manual × code and none × symptom, not in manual × symptom. If most cases need a list, the dimension is wrong. |
| `pairs` | list of `{id, kind}` | Deliberate relations to other cases. `kind` is `bounding` (same situation, opposite expected behaviour), `variant` (same input, one input field changed on purpose) or `invariant` (the input was changed in a way that must not change the result, such as an injected instruction or added noise; `check.py` requires equal `expected_fields`). Record each relation on both cases. Declared pairs are not reported as duplicates, so `check.py` holds them to their definition: a bounding pair must differ in `expected_fields`, a variant pair in `input_fields`. |
| `expected_source` | string or `null` | Where the expected result comes from: document and page with the quoted words, record id, rule, or "decision by <name>". |
| `confirmed_by`, `confirmed_on` | name, ISO date | Set only when a person confirms. Required for `status: "confirmed"`. The name is a person's: a value with a word such as "model", "claude", "assistant", "agent", "gpt" or "bot" in it is rejected and not counted as confirmed. The date is written `2026-11-29`. |
| `note` | string | The failure or gap a proposed case was written for, the reason for a rejection, or anything the next reader needs. |

**Independent cases.** Variants and duplicates repeat the same text, so they are not independent evidence. The scripts count one independent case per set of cases linked by declared `variant` pairs, by detected duplicates (similarity 0.5 or more), or by undeclared variants whose text is nearly the same (similarity 0.9 or more). Bounding pairs count as two. So does an undeclared pair with different input fields and a lower score: the report lists it for the user to decide, and it is merged only once it is declared a `variant`. The count does not depend on the `--threshold` the report is shown with.

A case sits either in the real set (`existing` or `confirmed`) or in staging (`proposed`). `check.py` fails on a proposed or rejected case whose file is in the real set.

## dimensions.json

Written only after the user approves it.

```json
{
  "feature": "run_triage",
  "dimensions": [
    {"name": "expected", "role": "behaviour",
     "question": "What should the feature do with this input?",
     "values": [
       {"id": "answer", "description": "Names a cause backed by evidence"},
       {"id": "abstain", "description": "Says the evidence is not enough", "negative": true}
     ]},
    {"name": "evidence", "role": "input",
     "question": "Where is the deciding evidence?",
     "values": [
       {"id": "manual", "description": "On a manual page"},
       {"id": "history", "description": "In a service record"},
       {"id": "none", "description": "Nowhere in what was supplied"}
     ]}
  ],
  "excluded": [
    {"cell": {"expected": "answer", "evidence": "none"}, "reason": "No evidence means the feature must abstain"}
  ],
  "basis": ["observed failures", "existing category field", "output schema"],
  "approved_by": "Name of the person",
  "approved_on": "2026-11-29",
  "tags_checked_by": "Name of the person"
}
```

Rules:

- Exactly one dimension has `"role": "behaviour"`. The rest have `"role": "input"`.
- Two to four dimensions, two to six values each. More than that and nobody reads the table.
- Mark behaviour values where the right result is to not answer (abstain, refuse, ask back) with `"negative": true`. The report counts their share.
- `excluded` lists combinations that cannot happen or do not matter, each with a reason in the user's words. They are not reported as gaps.
- Coverage is counted on pairs of dimensions, not on the full product. Three dimensions with four values each have 64 full combinations but 48 pairwise cells, and a pairwise table is something a person can review.
- `basis` records where the dimensions came from. Each entry is one of `"observed failures"`, `"real data"`, `"existing category field"`, `"output schema"`, `"prompt"`, `"code"`; anything else is rejected. If it includes neither `"observed failures"` nor `"real data"`, the report says the dimensions are hypotheses.
- `approved_by` is the person who approved the dimensions. While it is empty, the report says the dimensions are not approved and `check.py` fails.
- `tags_checked_by` is the person who looked over the tags assigned to existing cases. While it is `null`, the report says the gap counts rest on unchecked tags.

## Staging folder

`.eval-cases/staging/` mirrors the layout of the real case set, so a confirmed case moves with a plain file move. When the project keeps all cases in one file (a JSONL file, one test module), stage a file of the same name that holds only the new cases: confirming a case then means moving its entry into the real file, rejecting it means deleting its entry, and `check` loads the real entries plus the staged ones. New fixtures that a staged case needs go under `staging/` in the same relative place. Commit the staging folder (keep it out of `.gitignore`), so that proposed cases can be reviewed in a pull request.
