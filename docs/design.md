# Design

Status: 2026-11-29. The skill text and both scripts exist and have been run on one project (machine-fault-triage, 33 cases). The skill itself has not yet been tested with an agent following it.

## What the skill is

One job: create evaluation cases for one LLM feature. Four steps: choose, write, confirm, check. The first deliverable in any project is an HTML report of the cases that already exist, grouped by category, with gaps marked.

Out of scope: grading outputs, running cases, LLM judges, trace review tooling. Observed failures come in as a list from the user.

## Decisions and the reason for each

| Decision | Reason |
|---|---|
| Status and provenance live in `.eval-cases/registry.jsonl`, not in case files | Case loaders often reject unknown fields. The first test project's loader does (`extra="forbid"`). |
| A per-project `adapter.py` written by the agent | No generic script can read every case format. The adapter is the only project-specific code. |
| Two commands (`report.py`, `check.py`) that call the adapter themselves | An earlier draft had five scripts and a generated inventory file. Each extra command is a step an agent can skip or run on stale data. |
| Dimensions are approved by the user before any coverage number is shown | Coverage of dimensions nobody chose is meaningless and easy to inflate. On the first test project the single `category` field gave the gap script almost nothing to count: 2 of 18 categories contain both expected statuses. |
| Coverage is counted on pairs of dimensions | The full product grows too fast to review. Pairwise coverage is the standard compromise in combinatorial testing. |
| Dimensions from code and prompt are labelled hypotheses unless backed by observed failures or real data | Published guidance is consistent that cases should start from failures that happened, not from a brainstormed list. |
| The person confirms the expected result together with its source | A typed answer with no source cannot be re-checked later. Two existing skills treat hand-typed expected values as an anti-pattern for the same reason. |
| Deliberate pairs are stored in the registry, and independent cases are derived from them | A content-similarity check on the first test project found 5 similar pairs among 33 reports. Four were deliberate (same report, different device model). Without declared pairs they would be reported as duplicates. |
| No "quality" figure in the report | A hand-picked set is a robustness set. The only statistic shown is the smallest difference between two versions that the number of independent cases can detect. |
| Every proposed case gets a bounding partner | A case that checks a behaviour passes for a feature that always shows that behaviour. |
| Python standard library only, no model calls in any script | Works after `npx skills add` with nothing to install, no key, no cost, and the numbers are reproducible. |

## Scripts

Two commands, so an agent has little to get wrong. Both take the `.eval-cases` folder, call `adapter.py export` themselves, and exit non-zero with a one-line message on malformed input. Shared code lives in `scripts/caselib.py`.

### `report.py <dir> [--prompt FILE ...] [--threshold 0.5]`

Computes everything and writes `report.html` plus `report.json` (the same numbers, for the agent to read).

Without `dimensions.json`:

- cases per category, categories with one case;
- counts by `status` and `origin`, share confirmed by a person;
- similar pairs. Similarity is Jaccard on word 3-grams of the normalised `input` (Unicode NFKC, case-folded), threshold 0.5 by default; inputs that are the same text score 1.0 even when they have no words. The score is shown so the user can judge. Each pair is classified `declared` (listed in the registry), `conflict`, `duplicate` or `variant` (see `references/formats.md`);
- with `--prompt`: cases whose input shares a long run of words (ten or more) with the prompt text, or is a whole shorter example of at least three words, listed as prompt examples reused as cases;
- number of independent cases, and the smallest paired difference between two versions that this number can detect at 80% power. The number is computed with fixed constants and does not change with `--threshold`: an undeclared pair with different input fields is merged only when its text is nearly the same (0.9 or more).

With `dimensions.json`, additionally:

- cases per value of each dimension;
- for each pair of dimensions: the table of counts, empty cells (minus `excluded`), cells with one case;
- share of cases whose behaviour value is `negative`;
- cases with missing tags (reported, never guessed);
- staged cases counted separately, so the report shows "now" and "after these are confirmed".

Known limits, stated in the report: paraphrases are not caught by n-grams, inputs of one or two words match only when all their words are equal, text written without spaces between words is not compared word by word, and the detectable-difference figure assumes the two versions disagree on a fixed share of cases.

A case tagged with lists holds several situations. Entry i of each list describes situation i, and a pair table counts the case once per situation, not once per combination of its values.

The detectable-difference formula comes from a derivation, not from a source that was read in full. It ships with a simulation test (`tests/test_precision.py`) that draws paired outcomes and checks the stated power within tolerance. If the test disagrees with the formula, the formula is wrong.

HTML layout, top to bottom: one self-contained file, no network, readable without JavaScript, light and dark, printable.

1. **Header line**: cases, categories, independent cases, share confirmed by a person, share where the right result is to not answer. A line says so when dimensions are missing, are hypotheses, or rest on unchecked tags.
2. **Cases by category**: one section per project category (or per behaviour value when the project has none). Each case is a row: id, one-line input, expected behaviour, status (`confirmed`, `existing`, `proposed`), origin. Categories with one case are marked. Proposed cases appear in their category with the note saying what they were written for.
3. **Gaps**: for each pair of dimensions a small table of counts with empty cells marked, then the empty combinations in words.
4. **Similar cases**: conflicts first, then duplicates, variants and prompt reuse, with scores.
5. **What this set can tell you**: the detectable difference in one sentence, and the reminder that the set is hand-picked.

The report leads with the list because that is what a person opening it wants first: what cases do we have.

### `check.py <dir> [--prompt FILE ...]`

The gate before confirmation. Exit code 1 on any failure:

- `adapter.py check` fails (the project cannot load a staged case);
- a staged case is a duplicate of, or in conflict with, another case, or reuses a prompt example;
- a case has no registry row, or a row points at a missing case;
- a tag names a value that is not in `dimensions.json`, or a proposed or confirmed case has no tag for a dimension;
- `dimensions.json` exists and `approved_by` is empty;
- `status: "confirmed"` without `confirmed_by`, `confirmed_on` and `expected_source`;
- `confirmed_by` is empty or contains a word that names a model ("model", "claude", "assistant", "agent", "gpt", "bot" and similar, as in "Claude Fable 5.2" or "the model"), or is "ai" alone; `confirmed_on` is not a date like `2026-11-29`;
- an entry in `pairs` points at a missing case or is not recorded on both cases with the same `kind`;
- a `bounding` pair has equal expected fields, or a `variant` pair has equal input fields;
- an `invariant` pair has different expected fields, or an unchanged input;
- a proposed case quotes, in `expected_source`, a passage of four or more words that is in no source text (only when the adapter has a `sources` command);
- a staged case has a status other than `proposed`, or a proposed case has no `expected_source`;
- a case in the real set has status `proposed` or `rejected`.

## What was tested against the first project

The design was checked against a 33-case TOML set in a field-service triage library:

- 18 categories, 9 of them with one case; 7 cases (21%) expect "not enough data"; 3 attack cases; all in English.
- The loader forbids extra keys and rejects a case whose expected evidence is missing from the supplied documents. Hence the registry and the adapter `check` command.
- The prompt has no worked examples, so prompt reuse cannot be demonstrated on that project and needs a second example project.

## Open questions

1. **Testing the skill itself.** Planned: 5 to 6 small features with thin case sets, a failure-mode list written by a person for each, the same request run with and without the skill, three runs each, measuring how many listed failure modes the new cases cover. Whether to also measure how many deliberately broken prompts the new cases catch is undecided: it needs a runner and a grader per fixture, which is outside the skill but could live in this repo's `evals/`. Expect to detect only large effects (20 to 30 points) at this size.
2. **Features whose input is a conversation or an agent run.** Version 1 assumes one input per case. The inventory `input` field would need a convention for multi-turn cases.
3. **Similarity threshold.** 0.5 worked on one project. Needs a second and third before it is a default worth defending.
4. **One value per dimension.** The registry allows a list of values for a case that contains two situations. On the first project two of 33 cases needed it. Counting such a case in every combination of its values reported cells it does not contain, so lists are now read by position. A list of tag objects, one per situation, would be more explicit and is not ruled out.
5. **Who confirms tags.** Tags assigned by the agent decide every number in the report. The current rule is that the user checks them; a lighter mechanism (confirm per category, not per case) may be enough.
6. **Trigger description.** Needs the usual trigger test (about 20 queries, half near-misses) before publishing.

## Order of work

1. `caselib.py`, the adapter for the first project, and `report.py` without dimensions: the first real report.
2. Dimensions and tags for the first project; gaps in `report.py`.
3. `check.py`, and the simulation test for the detectable difference.
4. First full run of the skill on the first project: new cases proposed, confirmed by the owner.
5. Second example project with prompt examples and no existing cases.
6. Skill test (open question 1), trigger test, README with results.
