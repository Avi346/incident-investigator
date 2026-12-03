# Pre-registration

Frozen before any Test A result is scored. The freeze is the git tag `freeze`. Nothing below changes after it.

## Data
- Test A: RCAEval RE2 Online Boutique, repetitions 2 and 3, 60 cases. Test B (Train Ticket) is dropped for time.
- Dev (Online Boutique repetition 1, 30 cases) was the only data used for prompts, thresholds and choices.

## Methods (all frozen at the tag)
- Agent model: `minimaxai/minimax-m3.1-flash` on NVIDIA, temperature 0, max 16,000 tokens per call. Judge: `openai/gpt-oss-120b` on Groq.
- Prompt: v1 (`investigator/agents/common.py`).
- Budgets: single agents 10 LLM calls and 12 tool calls; specialists 4 calls and 6 tool calls each; coordinator 3 calls; at most 2 feedback or re-check rounds.
- L0, S1, S2, S3, S4, M2, M3 as in `DECISIONS.md`; baselines BARO and multi-source BARO from RCAEval.
- Evaluator for M2 and M3: **rules**. Dev AC@1: S2 (rules) 0.867, S3 (judge) 0.767, S4 (hybrid) 0.800, so neither beat rules by 3 cases.
- Abstention threshold τ per method: the values in `results/taus.json` at the tag (highest τ that answers at least 70% of dev cases). A case is abstained if the model abstains, the evaluator finds the evidence insufficient, or confidence < τ. The ranked list is always scored.
- M3 routing threshold: 0.7 (the value set before dev; not tuned, for time). On dev, M3 called the logs specialist in 10 of 30 cases.

## Hypotheses and tests (alpha 0.05)
| | Hypothesis | Metric | Test |
| --- | --- | --- | --- |
| H1a | S2 has a higher indicator hit rate than S1 | indicator hit rate | exact McNemar, one-sided in the stated direction |
| H1b | Hybrid is within 10 F1 points of the best single evaluator on the claim set, using at most 40% of the judge's requests | F1 at flagging not-fully-supported claims | paired bootstrap (10,000 draws), one-sided |
| H1c | S2, S3, S4 differ in AC@1 | AC@1 | Cochran's Q |
| H2 | M2 and the single agent with the same evaluator differ in AC@1 | AC@1 | exact McNemar, two-sided |
| H3 | M3 is no more than 10 points worse than M2 on AC@1 and uses at least 25% fewer tokens | AC@1, total agent tokens | paired bootstrap one-sided lower 95% bound above -10 points; token saving point estimate >= 25% with a 95% CI |

- Holm correction across H1a, H1b, H1c. H2 and H3 at alpha 0.05 each.
- With 60 paired cases only large differences (roughly 20 points or more) are detectable; smaller gaps are reported as inconclusive.
- Also reported without headline claims: AC@3, Avg@5, citation validity, citations per case, coverage, accuracy when answered, abstention precision, AURC, cost, per-fault breakdown, BARO baselines.

## Deviations from the roadmap (time)
- Test B, the HTML report and the optional extras are dropped.
- H1b uses a reduced claim set: the 40 labelled dev claims plus 48 broken copies of the 25 supported ones (8 per error type: fake id, wrong service, reversed direction, outside the window, impossible path, wrong kind). No evaluator threshold was tuned on these claims. The roadmap's 110 natural test claims are not labelled.
- To fit the deadline, Test A runs of L0, S1 and S2 started before the freeze. None of those methods depends on a dev-tuned value (τ is applied afterwards), their code did not change after the runs started, and no Test A result was scored or compared with the answers before the tag (the runner's progress log does print each case's top suspects).
- MiniMax is not fully repeatable at temperature 0; every run is cached and reported once, with no reruns of finished cases.

## Extension: Train Ticket (added Dec 3, after the Test A results)
Frozen before any Train Ticket agent run. The freeze is the git tag `freeze-tt`. The Test A results above were already known when this was written, so this is a replication on a second system, not a new search.

### Data
- Test B is brought back and enlarged: RCAEval RE2 Train Ticket, all 3 repetitions, 90 cases (64 services). Repetition 1 was already prepared; repetitions 2 and 3 are added with new random IDs, the same preprocessing and the same leakage scan. Existing IDs and Online Boutique data do not change.
- No Train Ticket case is used for tuning. Prompts, budgets, τ (from `results/taus.json`) and the M3 routing threshold 0.7 stay as frozen at `freeze`.

### Methods
- L0, S1, S2, S4, M2, M3, BARO and multi-source BARO, unchanged.
- S3 is left out: the Groq free quota (200K tokens a day) cannot cover it in time, and on Test A it tied S2 and S4 exactly.

### Hypotheses and tests (alpha 0.05)
Primary analysis: the 150 pooled test cases (Test A 60 + Train Ticket 90), paired by case. Each system is also reported on its own.
| | Hypothesis | Test |
| --- | --- | --- |
| H1a | S2 has a higher indicator hit rate than S1 | exact McNemar, one-sided |
| H1c | S2 and S4 differ in AC@1 (replaces Cochran's Q, since S3 is left out) | exact McNemar, two-sided |
| H2 | M2 and S2 differ in AC@1 | exact McNemar, two-sided |
| H3 | M3 is no more than 10 points worse than M2 on AC@1 and uses at least 25% fewer tokens | paired bootstrap as above |
- Holm correction across H1a, H1b (claim test, unchanged), H1c. H2 and H3 at alpha 0.05 each.
- With 150 paired cases, differences of roughly 12-15 points become detectable.
- Secondary: AC@1 lift over chance per system (1/12 for Online Boutique, 1/64 for Train Ticket), since the two systems have different chance levels.
