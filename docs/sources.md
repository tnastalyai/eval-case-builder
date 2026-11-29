# Sources

What the design draws on, and how closely each source was read. "Read" means the page or file was read in full or nearly so. "Partly" and "abstract" mean exactly that. Collected 2026-11-28.

## Guidance on choosing and writing cases

| Source | Read | Used for |
|---|---|---|
| Hamel Husain, Shreya Shankar: evals FAQ — https://hamel.dev/blog/posts/evals-faq/ | first 100k characters | Start from error analysis; about 100 traces, annotate 30 yourself first; dimensions and tuples for synthetic inputs |
| Hamel Husain: LLM judge post — https://hamel.dev/blog/posts/llm-judge/ | read | Label quality, judge versus human agreement |
| Anthropic: Demystifying evals for AI agents — https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents | read | Test where a behaviour should and should not occur; 20 to 50 tasks from real failures; a 0% pass rate suggests a broken task |
| Anthropic docs: develop test cases — https://platform.claude.com/docs/en/test-and-evaluate/develop-tests | read | Edge cases: irrelevant, harmful and ambiguous input |
| Eugene Yan: eval process — https://eugeneyan.com/writing/eval-process/ | read | Balance of passing and failing examples |
| OpenAI: evaluation best practices — https://platform.openai.com/docs/guides/evaluation-best-practices | partly | Do not misrepresent production traffic |
| CheckList — https://arxiv.org/abs/2005.04118 | abstract | Capability by test type matrix |
| Who Validates the Validators — https://arxiv.org/abs/2404.12272 | abstract | Criteria drift |

## Talks (auto-generated captions, read as transcripts)

| Video | Used for |
|---|---|
| Dave Ebbelaar: How to Systematically Setup LLM Evals — https://www.youtube.com/watch?v=a3SMraZWNNs | Analyze, measure, improve; raw events as cases; human before model judge |
| Hamel Husain: Error Analysis — https://www.youtube.com/watch?v=e2i6JbU2R-s | A failure mode seen in traces becomes several cases |
| Hamel Husain: LLM Evals: Common Mistakes — https://www.youtube.com/watch?v=GL0XhAj5LPE | Saturation at about 30; do not brainstorm failures a priori; the offline set is a robustness set |
| Hamel Husain: How to Automate AI Evals (Correctly) — https://www.youtube.com/watch?v=tqUDjc1HzO4 | What an agent should and should not do; the person owns labels and priorities |
| Hamel Husain and others: Paired Error Analysis With AI Agents — https://www.youtube.com/watch?v=FzO7NRe_7VA | Some failures are product problems, not cases |
| Evidently AI: LLM evaluation datasets — https://www.youtube.com/watch?v=Do6KAkutKbc | Happy path, edge cases, adversarial; a living set |
| How to Build an AI Eval Dataset From Real Failures — https://www.youtube.com/watch?v=8GStX0tpUQ0 | First cases from the bug tracker; tag, count, dedupe (secondary source) |
| QA Wolf: AI Prompt Evaluation Beyond Golden Datasets — https://www.youtube.com/watch?v=1a4PRgA8dg4 | The opposing view: random recent production samples instead of a curated set |

Not read (captions unavailable at the time): https://www.youtube.com/watch?v=bdMHQLvtVaQ, https://www.youtube.com/watch?v=BsWxPI9UM4c, https://www.youtube.com/watch?v=3rlYBCDK0K4.

## Measurement

| Source | Read | Used for |
|---|---|---|
| Adding Error Bars to Evals — https://arxiv.org/html/2411.00640v1 | read | Clustered standard errors, paired comparison sample size |
| Small-sample critique — https://arxiv.org/html/2503.01747v3 | first 100k characters | CLT intervals undercover below a few hundred items; use Wilson or Beta |
| tinyBenchmarks — https://arxiv.org/html/2402.14992 | read | Why item response theory is not usable at this scale |
| muteval — https://pypi.org/project/muteval/ | read | Mutation testing for prompts (alpha) |
| TestGenEval, MutGen, Meta ACH — https://arxiv.org/abs/2410.00752, https://arxiv.org/html/2506.02954v6, https://arxiv.org/abs/2501.12862 | snippets | Mutation score, not coverage, as the yardstick for generated tests |

## Existing skills

| Skill | Read | Note |
|---|---|---|
| ai-evals-course/synthetic-scenarios-skill | in full | Dimensions shown to the person; coverage set and challenge set; expected values computed with a recorded source |
| confident-ai/eval-skills (eval-dataset and siblings) | SKILL.md and main scripts; some scripts searched only | Provenance and reviewed-by semantics; group-disjoint splits; duplicate ids only |
| braintrustdata/eval-library (build and size eval dataset) | the two skills in full | Coverage matrix with negative cases; sizing in prose |
| agentailor/skills (agent-eval-cases) | in full | Observed failures only; bounding pairs; hand-typed expected values as an anti-pattern |
| hamelsmu/evals-skills, ai-evals-course/evals-skills | several skills | Error analysis and synthetic inputs; no case file schema |
| anthropics/skills (skill-creator) | read | How to test a skill: with and without, trigger queries |

No skill was found that ships a content-based duplicate check, a check for prompt examples reused as cases, a gap report before cases are written, or an HTML list of cases grouped by category. "Not found" is the accurate wording: not every file of every skill was read.

## Skill authoring

- Agent Skills specification — https://agentskills.io/specification
- Anthropic skill authoring best practices — https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices
- vercel-labs/skills docs — https://github.com/vercel-labs/skills
