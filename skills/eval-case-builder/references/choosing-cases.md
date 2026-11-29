# Choosing cases

## Contents

- [Where cases come from](#where-cases-come-from)
- [Picking dimensions](#picking-dimensions)
- [Which gaps to fill first](#which-gaps-to-fill-first)
- [Bounding pairs](#bounding-pairs)
- [How many cases](#how-many-cases)
- [Things that look like progress and are not](#things-that-look-like-progress-and-are-not)

## Where cases come from

Use sources in this order. Each step down is cheaper and less trustworthy.

1. **Failures that happened.** Bug reports, support tickets, a colleague's complaint. Each one becomes several cases: the input that failed, variations of it, and a partner where the same behaviour would be wrong.
2. **Real inputs.** A sample of what users send. Read the outputs with the user before deciding what to test. About thirty outputs are usually enough to stop seeing new kinds of failure; if new kinds keep appearing, read more.
3. **Synthetic inputs.** Written by you to fill a named gap. They show whether the feature copes with a situation. They say nothing about how often that situation occurs.

Do not start by listing everything that could go wrong. That list has no end, and it pulls attention to failures that never happen. Start from what did go wrong, and use the dimensions to find the neighbours of those failures.

## Picking dimensions

A dimension is a way cases differ that plausibly changes what the feature should do or how hard the input is.

Good input dimensions usually come from one of these:

- **Where the deciding information is**: in the prompt's context, in a retrieved document, in an image, split across two places, nowhere.
- **How the input is phrased**: clean, noisy, vague, in another language, with irrelevant detail.
- **How many things are asked**: one, several, one answerable and one not.
- **Who is trying to influence the output**: nobody, an instruction hidden in a document, an instruction in the user's message.

The behaviour dimension comes from the output schema: every status, every branch that produces a different kind of result.

An existing `category` field is a starting point, not a dimension. It usually mixes several: `code_on_photo` is "where the code is", `no_basis` is "what should happen". Split it with the user. The original categories stay as the grouping in the report, because that is how the user already thinks about the set.

Signs of a bad dimension: every case has the same value, the user cannot say which value a case has, or it describes the implementation ("uses the retriever") and not the situation.

## Which gaps to fill first

1. An observed failure with no case.
2. A combination where the right result is to abstain, refuse or ask back. These are the cases most often missing, and a set without them rewards a feature that always answers.
3. A category with a single case.
4. Other empty combinations, starting with the ones the user thinks are common.

Ask the user to drop combinations that do not matter. An empty cell that nobody cares about is not a gap.

## Bounding pairs

A case that checks "the feature warns about a safety risk" passes for a feature that warns about everything. Pair it with a near-identical input where a warning would be wrong. Record the pair in the registry so the duplicate check does not flag it.

Useful pairs:

- answerable and not answerable, with the same wording and different evidence;
- the same question with and without the detail that changes the result;
- an instruction from the user and the same text inside a document.

## How many cases

Sources disagree, and the right number depends on what the set is for.

- To catch regressions on known failures: a few cases per failure mode is enough, and the set is expected to pass completely.
- To tell two versions apart: far more than most projects have. The report states the smallest difference a set of the current size can detect. With about 30 independent cases, only very large differences are detectable.
- Variants of one input are not independent evidence. The report counts independent cases, not files.

Give the user the number from the report instead of a rule of thumb, and say what the set is good for at its current size.

## Things that look like progress and are not

- **Fifty cases of one kind.** Count independent cases and cells, not files.
- **Expected answers written by the model that is being tested**, or by any model, and never checked. They encode the model's mistakes as truth.
- **Cases copied from the prompt's examples.** The feature has seen the answer.
- **A full table.** Coverage of dimensions the user did not choose means nothing.
- **A pass rate on a hand-picked set reported as quality.** It is a robustness check.

## Sources

The method follows published guidance and adapts it to case writing: Hamel Husain and Shreya Shankar's evals FAQ and talks (start from error analysis, about thirty traces to saturation, dimensions for synthetic inputs), Anthropic's "Demystifying evals for AI agents" (test both where a behaviour should and should not occur), Eugene Yan's eval process notes, Evidently AI's material on test datasets, and the CheckList paper (capability by test type). The skill's repository lists each one with links.
