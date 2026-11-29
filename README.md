# eval-case-builder

An agent skill that does one thing: it builds evaluation cases for an LLM feature.

It shows the cases you already have as an HTML report, helps you choose the missing ones, writes them in your project's own format, and keeps every new case out of the real set until a person has confirmed its expected result against a source.

It does not grade outputs, run evals or write LLM judges. Use it next to whatever eval tool you already have.

```bash
npx skills add tnastalyai/eval-case-builder
```

Then ask your agent: "what eval cases do we have for this prompt?" or "add some tests for this prompt".

## The problem

A model can write fifty plausible test cases in a minute. They tend to repeat the happy path, and their expected answers are the model's own guesses. A suite built that way mostly measures whether a model agrees with itself.

Choosing cases is the hard part, and it needs three different kinds of work:

| Who | Does what |
|---|---|
| You | Decide what matters and confirm what is true |
| The agent | Reads the code, proposes, writes |
| Scripts | Count what is covered, so that the counting is not left to a model |

## What you get

**A report of the cases you have.** One self-contained HTML file: every case under its category with a one-line input and its expected behaviour, then the gaps, then similar cases. [Example report](examples/machine-fault-triage/report.html) for a 33-case set.

**Gaps counted on dimensions you approved.** The agent proposes two to four dimensions (what the feature should do, where the deciding evidence is, how the input is phrased). You change them and strike out combinations that make no sense. Only then are empty combinations counted.

**Checks that most hand-built sets never get:**

- near-copies of the same case, found by content and not by id;
- pairs with the same input and different expected results, where one label must be wrong;
- cases that repeat an example from the prompt, where the feature has already seen the answer;
- the share of cases where the right result is to not answer;
- how many independent cases the set really has, once variants are counted once.

**New cases with a source.** Each proposed case records where its expected result comes from (a page and quote, a record, a rule, or your decision), and gets a partner case where the opposite behaviour is right. Proposed cases wait in a staging folder. `check.py` loads them with your project's own loader and refuses copies.

**No quality score.** A hand-picked set checks robustness. Its pass rate does not estimate quality in production, so the report shows none. It states one narrower thing: the smallest difference between two versions that this many independent cases can detect. For the example set the answer is that 29 cases cannot detect any difference at 80% power, and 39 would be needed.

## How it works

Four steps. The first needs nothing from you.

1. **See.** The agent finds the prompt, the output schema and the existing cases, writes a small adapter for your case format, and builds the report.
2. **Choose.** You say what the feature has got wrong so far. The agent proposes dimensions, you approve them, the report shows the gaps, and you pick which to fill.
3. **Write.** The agent writes the cases in your format in a staging folder, each with its source and a bounding partner, and runs the checks.
4. **Confirm.** You see each case with its quoted source and confirm, change or reject it. Only confirmed cases move into the real set.

Everything the skill keeps lives in one folder, `.eval-cases/`. Your case files never change shape.

| File | Purpose |
|---|---|
| `adapter.py` | Reads your case files into one neutral shape. Written once per project. |
| `registry.jsonl` | Per case: tags, origin, status, source, who confirmed |
| `dimensions.json` | The dimensions you approved |
| `staging/` | Proposed cases, not yet confirmed |
| `report.html` | The report |

Two commands do all the counting. Both need only Python 3.10+ and the standard library, make no network or model calls, and give the same numbers for the same files.

```bash
python3 scripts/report.py .eval-cases [--prompt PROMPT_FILE]
python3 scripts/check.py  .eval-cases [--prompt PROMPT_FILE]
```

## Principles

The method follows published guidance on evals and applies it to case writing.

- **Start from what went wrong.** Failures that happened are the best source of cases. A list of everything that could go wrong has no end.
- **Look at real inputs before inventing synthetic ones.** Synthetic cases show whether a feature copes with a situation. They say nothing about how often it occurs.
- **Test both sides.** A case that checks "warns about a risk" passes for a feature that warns about everything.
- **A person before a model.** An expected answer that nobody checked encodes the model's mistakes as truth.
- **Count, do not estimate.** Coverage is counted by a script on dimensions a person chose.
- **Say what the set cannot tell you.** Thirty cases cannot separate two good versions.

Sources, and how closely each was read, are in [docs/sources.md](docs/sources.md). The design decisions and their reasons are in [docs/design.md](docs/design.md).

## Limits

- Similarity is computed on shared word sequences. It finds copies and light edits, and misses paraphrases.
- The skill works on one feature at a time, with single-turn inputs. Multi-turn conversations as cases are untested.
- The scripts have been run on one real project so far (TOML cases, 33 of them). The adapter approach is meant for any format, and that claim has little evidence behind it yet.
- Tests run on Python 3.12 and 3.14. The 3.10 floor is not yet verified by a run.

## Development

```bash
python3 -m unittest discover -s tests
```

## Licence

Apache 2.0. See [LICENSE](LICENSE).
