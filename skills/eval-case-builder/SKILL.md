---
name: eval-case-builder
description: Builds evaluation test cases for an LLM feature and shows the case set as an HTML report grouped by category. Reads the feature's prompt, output schema and existing cases, finds which situations have no case, writes the missing cases in the project's own format, and keeps every new case marked unverified until a person confirms its expected result against a source. Use when the user asks what eval or test cases they have, wants more or better cases for a prompt, agent, RAG or extraction feature, asks which cases are missing, how to cover edge cases, refusals or "not enough data" answers, mentions a golden dataset, eval dataset or regression set, or worries that their cases only cover the happy path. Use it even when they only say "add some tests for this prompt". It does not grade outputs, run evals or write LLM judges.
compatibility: Needs Python 3.10+ (standard library only) to run the bundled scripts. No API keys, no network.
---

# eval-case-builder

Create evaluation cases for one LLM feature, in four steps:

1. **See** what cases exist, as an HTML report.
2. **Choose** which cases are missing, with the user.
3. **Write** them in the project's own format.
4. **Confirm**: a person confirms each expected result and its source.

Grading, running the cases and LLM judges belong to whatever eval tool the project already uses. Leave them alone.

## Why a person is in the loop

A model can write fifty plausible cases in a minute. Those cases tend to repeat the happy path, and their expected answers are the model's own guesses, so a suite built that way mostly measures agreement between two model outputs. The useful parts are the ones a model cannot do alone: the person decides what matters and confirms what is true, and scripts count what is covered. Keep that division of work even when the user asks you to "just generate some".

## What the skill keeps in the project

One folder at the project root, `.eval-cases/`. The project's own case files never change shape, because many case loaders reject unknown fields.

| File | Written by | Purpose |
|---|---|---|
| `adapter.py` | you, once per project | Reads the project's case files and prints them in one neutral shape |
| `registry.jsonl` | you | Per case: tags, origin, status, source, who confirmed |
| `dimensions.json` | you, after the user approves | What coverage is counted on |
| `staging/` | you | New cases in the project's format, not yet confirmed |
| `report.html` | `report.py` | The case list grouped by category, with gaps |
| `report.json` | `report.py` | The same numbers as the report, for you to read |

Two commands do all the counting. Both are in the `scripts/` folder next to this file, and both call the adapter themselves, so the numbers are never stale:

```bash
python3 SKILL_DIR/scripts/report.py .eval-cases [--prompt PATH_TO_PROMPT_FILE]
python3 SKILL_DIR/scripts/check.py  .eval-cases [--prompt PATH_TO_PROMPT_FILE]
```

Run them from the project root. `SKILL_DIR` is the folder that holds this file.

Read `references/formats.md` before writing the adapter or any file in `.eval-cases/`. It has the exact schemas.

## Step 1: See

This step needs nothing from the user except which feature to look at. Work on one feature at a time: one prompt or pipeline with one kind of output.

1. Find the feature: the prompt text, the output schema, the code that calls the model. Note every distinct behaviour the output can express (answer, abstain, ask back, refuse, several results at once).
2. Find the existing cases, in whatever format they are in. If there are none, continue with an empty set.
3. Write `.eval-cases/adapter.py` for this project.
4. Create `registry.jsonl` with one row per case: `status: "existing"`, `origin: "unknown"`, no tags yet.
5. Run `report.py` and open `report.html` for the user, or give them the path.

At this point the report lists every case under the project's own category with a one-line description and its expected behaviour. It marks categories with one case, similar pairs, pairs whose labels conflict, and cases that repeat an example from the prompt. It says that gaps are not counted yet.

If the user only asked what cases they have, stop here and tell them the two or three things that stand out.

## Step 2: Choose

**Start from what went wrong.** Ask: "What has this feature got wrong so far?" Bug reports, support tickets and complaints describe failures that happened, which makes them the best source of cases. Write each one down in the user's words. Failures that are product problems (a missing feature, a confusing screen) belong in the issue tracker; say so and leave them out.

**Agree on dimensions.** Coverage only means something relative to dimensions the user agrees with. Propose two to four:

- exactly one **behaviour** dimension: what the feature should do (answer, abstain, ask back);
- one to three **input** dimensions: ways the input varies that plausibly change the outcome.

Take them from observed failures first, then from fields the cases already have (a `category` field usually mixes two dimensions and can be split), then from the prompt and schema. `references/choosing-cases.md` explains how. Show the proposal as a small table, let the user change it, and ask which combinations make no sense. Write `dimensions.json` only after they approve. If nothing in it comes from observed failures or real data, say that the dimensions are hypotheses.

**Tag the cases.** For each existing case set its tags in the registry. Reuse the project's own fields where they map directly. Then settle two things with the user in one short exchange:

- the tags you assigned by judgement, because every number depends on them;
- the similar pairs from the report: which are deliberate (record them as `pairs`), which are accidental copies, and for conflicts, which label is right;
- existing cases that repeat an example from the prompt: replace the case or change the prompt's example.

Also ask how the existing expected answers were produced, and set `origin`.

**Run `report.py` again.** It now shows the gaps: empty combinations, combinations with one case, the share of cases where the right result is to not answer, and how many independent cases the set has.

**Pick what to fill**, with the user, in this order: observed failures with no case, combinations where the feature should abstain or refuse, categories with a single case, other empty combinations. A handful of cases per round keeps confirming them a ten-minute job.

## Step 3: Write

For each case:

1. **Write it in the project's format**, in `.eval-cases/staging/`, mirroring the layout of the real case set. Reuse existing fixtures (documents, records, images). If a case needs a new fixture, write it under `staging/` too and say so.
2. **Derive the expected result from a source** and record it: a page and quote, a database row, a rule in the spec. If no source decides it, the case needs a product decision. Ask the user what should happen and record their answer as the source. When the right result is to abstain because the documents say nothing, the source is that absence: name what you searched, quote the nearest passage and say why it does not decide the case, and quote the rule that tells the feature to abstain. Copy quotes word for word: when the adapter has a `sources` command, `check.py` fails on a quoted passage it cannot find.
3. **Give it a bounding partner**: a near-identical case where the opposite behaviour is right. The partner may be an existing case; adding the pair to that case's registry row is expected. Reusing the partner's wording is the point of the pair, and declared pairs are not reported as copies. When the partner must give the same result despite a change (the same ticket with and without an injected instruction), record the pair as `invariant`. A case that checks "warns about a risk" passes for a feature that warns about everything.
4. **Add a registry row**: `status: "proposed"`, `origin: "model"`, tags, `pairs` (on both cases), `expected_source`.

Several cases per failure mode are better than one. A single case cannot tell a real fix from luck.

Then run `check.py`. It loads the staged cases with the project's own loader, and fails if a staged case is a near-copy of another case, repeats an example from the prompt, or has a registry row without a source (and, once dimensions exist, without tags). Fix or drop what it reports. A case the project cannot load is not a case.

## Step 4: Confirm

Read `references/confirming.md` first. Show the user each proposed case: the input, the expected result, and the quoted source it was derived from.

- Confirmed: move the file into the real case set, set `status: "confirmed"`, `confirmed_by`, `confirmed_on`.
- Rejected: delete the file, set `status: "rejected"` and put the reason in `note`.
- Unsure: leave it in staging. Unconfirmed cases stay out of the real set.

Only a person confirms. Do not set `confirmed_by` to yourself, and if the user says "they all look fine" without having seen the sources, show the sources.

Run `report.py` once more, so the user leaves with the current picture.

## What the report must not claim

A hand-picked case set is a robustness set. Its pass rate does not estimate quality in production, so the report shows no quality figure. It states one narrower thing: how large a difference between two versions of the feature this many independent cases can detect.

## When the user is not there to answer

Steps 2 and 4 need a person. If the user is away, do Step 1 in full, then go only this far:

- Look for recorded failures yourself (issue files, logs, a changelog). If there are none, say that everything you propose is synthetic.
- Put the proposed dimensions in your message as a table. Do not write `dimensions.json`; an unapproved file would make every gap count look agreed.
- You may stage a handful of cases for gaps that are obvious without dimensions (a behaviour in the output schema that no case expects). Leave their tags empty and start each `note` with "Provisional:".
- Do not stage a case whose expected result needs a product decision. List the question instead.
- End with the confirmation blocks from `references/confirming.md` and the list of what is waiting for the user. Confirm nothing.

## When the project has no cases at all

Step 2 matters more here. Ask for ten to thirty real inputs if any exist and read their outputs with the user before proposing dimensions. If there is no real data, say plainly that the first cases are synthetic and start small. Ten confirmed cases that cover every behaviour are a better start than a hundred unconfirmed ones.

## Reference files

- `references/formats.md`: the adapter contract and the schemas of `registry.jsonl` and `dimensions.json`. Read before Step 1.
- `references/choosing-cases.md`: where cases come from, how to pick dimensions, bounding pairs, how many cases. Read before Step 2.
- `references/confirming.md`: what a person confirms and how to present it. Read before Step 4.
