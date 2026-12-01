# Evidence-Aware Incident Investigator — Project Roadmap

Nov 18, 2026 · revised Dec 1, 2026 · @sfsgdf

## Summary

You will build an AI system that names the **root-cause service** of a microservice incident from logs, metrics and traces. It **cites the telemetry behind every claim**, an **evaluator checks those claims**, and the system **abstains** when the evidence is weak.

The study answers three research questions:

1. **Which evaluator checks the agents' evidence best:** rules, an LLM judge, or a hybrid of the two?
2. **Does splitting the work between two specialist agents beat one agent**, at an equal budget?
3. **Does calling the second specialist only when the evidence is weak** keep accuracy at a lower cost?

| | |
| --- | --- |
| **Effort** | About 7 days of building, about 9 quota-days of test runs, 2–3 days of analysis |
| **Cost** | Free tiers: about 7,100 Gemini requests and 500–1,450 Groq requests |
| **Stack** | Python, Gemini API, Groq API, LangGraph, Pydantic, DuckDB, Parquet, Drain3, FastAPI, pytest, GitHub Actions |
| **Scoring** | Diagnoses against [RCAEval](https://github.com/phamquiluan/RCAEval) labels; evaluators against hand labels and known corruptions. No LLM grades any result |

## Background in two minutes

- **Microservices:** an app split into many small services (cart, payment, login) that call each other. A fault in one spreads to its callers, so many services look broken at once.
- **Root cause:** the service where the fault started. The ones that only look broken are **victims**.
- **Telemetry:** **logs** (text lines such as `ERROR timeout`), **metrics** (numbers such as CPU % and latency) and **traces** (which service called which, and how long each call took).

## Research questions and hypotheses

Each hypothesis has one main metric and one test, all fixed before the test set is touched. A null result is still a result, and you report it as one.

| RQ | Hypothesis | Main metric | Test |
| --- | --- | --- | --- |
| RQ1 | **H1a:** the rule evaluator (S2) has a higher indicator hit rate than no evaluator (S1) | Indicator hit rate | McNemar |
| RQ1 | **H1b:** the hybrid (S4) gets within 10 F1 points of the best single evaluator on the offline claim set, using at most 40% of the judge's requests | F1 at catching unsupported claims | Paired bootstrap, one-sided |
| RQ1 | **H1c:** rules, judge and hybrid (S2, S3, S4) give different AC@1 inside the agent. No direction is assumed | AC@1 | Cochran's Q |
| RQ2 | **H2:** fixed multi-agent (M2) and the single agent with the same evaluator differ in AC@1 at an equal budget. No direction is assumed | AC@1 | McNemar |
| RQ3 | **H3:** adaptive (M3) is no more than 10 points worse than M2 on AC@1, and uses at least 25% fewer tokens | AC@1, total tokens | Paired bootstrap, one-sided; token savings with a 95% CI |

**Why the margins are 10 points, not 5.** With 90 test cases, a 5-point margin would fail most of the time even if the two methods were exactly equal. Proving 5 points would take about 400–600 cases. A 10-point margin is what this test set can actually resolve, and the report says so.

**How much the test set can detect.** With 90 paired cases, AC@1 differences of about 14–20 points show up reliably. Smaller gaps are reported as inconclusive, not as wins.

**Multiple tests.** RQ1 has three tests, so apply a Holm correction across those three. RQ2 and RQ3 have one test each, at α = 0.05.

Also reported, but without headline claims: the classical baselines, a per-fault-type breakdown, the no-tool LLM (L0), Test A against Test B, and abstention quality.

## Data

[RCAEval](https://huggingface.co/datasets/phamquiluan/RCAEval) RE2, **Online Boutique** (12 services) and **Train Ticket** (64 services). Each has 90 cases: 6 fault types (CPU, memory, disk, socket, delay, loss) × 5 root-cause services × 3 repetitions ([paper](https://arxiv.org/html/2412.17015)). These two are among the few RE2 systems with all three signals; Sock Shop has no traces.

| Split | Cases | Used for |
| --- | --- | --- |
| Dev | Online Boutique repetition 1, 30 cases | Prompts, budgets, thresholds, choosing the evaluator for M2 and M3 |
| Test A | Online Boutique repetitions 2–3, 60 cases | Main results |
| Test B | Train Ticket repetition 1, 30 cases | Unseen-system check: prompts never saw this system |

Hypothesis tests use all 90 test cases, paired by case. Every table also shows Test A and Test B separately, plus lift over chance, because 12-service and 64-service systems have different chance levels.

### Leakage controls

- [ ] **Opaque case IDs.** Folder names contain the answer (for example `re2tt_ts-order-service_cpu_1`), so every case gets a random ID. Agents and tools see only that ID.
- [ ] **Labels live in one place.** Only the `scoring` package reads `cases.parquet`, and a test fails if any other code imports it.
- [ ] **Scan for injection traces.** Search logs, metric names and tool outputs for whole-word matches of `stress-ng`, `tc qdisc`, `chaos`, `inject`, `fault` and `root cause`. Review hits by hand and remove real leaks.
- [ ] **Same alert time for every method:** the injection time, RCAEval's convention. Listed as a limitation.
- [ ] **No test outcome is opened before the freeze**, including the baselines' results.

## How the system works

```mermaid
flowchart TD
    RAW[Raw logs, metrics, traces] --> PRE[Preprocess once: log templates, z-scores, call graph]
    PRE --> STORE[(DuckDB evidence store)]
    STORE --> TOOLS[8 tools that return evidence IDs]
    TOOLS --> AGENTS[One agent, or two specialists plus a coordinator]
    AGENTS --> EVAL[Evaluator: none, rules, LLM judge or hybrid]
    EVAL -- follow-up questions, at most 2 rounds --> AGENTS
    EVAL --> OUT[Top-5 services, fault type, citations, abstain flag]
    OUT --> SCORE[Scorer: the only code that sees labels]
```

### 1. Preprocessing (no AI, run once)

RE2 logs and traces run to tens of millions of lines per system, far too much for any AI, so plain code summarises them first.

| Signal | What you compute | Tool |
| --- | --- | --- |
| Logs | Group similar lines into templates ("User <*> failed login"), mask numbers and IDs, and count each template per minute before and during the incident | Drain3 |
| Metrics | Robust z-score per minute against the pre-incident window (median and MAD), the onset minute, and a kind tag (cpu, mem, disk, socket, latency, error, other) | pandas / DuckDB |
| Traces | Caller→callee call graph; per edge per minute, call count, p50 and p95 latency, error rate, and their z-scores | pandas / DuckDB |

Every summary row gets a deterministic **evidence ID**, such as `met:<case>:<metric>:<t0>-<t1>`, `log:<case>:<service>:<template>:<t0>-<t1>` or `edge:<case>:<caller>><callee>:<t0>-<t1>`. Check the metric-kind tags by hand on all Online Boutique metric names and 50 Train Ticket names, because the indicator hit rate depends on them.

### 2. Tools

| Tool | Returns | Given to |
| --- | --- | --- |
| `list_services` | Service names and which signals exist for each | All agents |
| `dependency_graph(window, service?)` | Caller→callee edges with call counts, at most 80 | Telemetry agent, single agent |
| `top_anomalous_metrics(service?, kind?, window, k ≤ 15)` | Metric ID, service, peak z, onset minute | Telemetry agent, single agent |
| `metric_summary(metric_id, window)` | Baseline and incident mean, peak z, onset; never the raw series | Telemetry agent, single agent |
| `edge_stats(service?, direction, window, k ≤ 15)` | Edges ranked by the z-score of p95 latency or error rate | Telemetry agent, single agent |
| `top_log_templates(service?, level?, window, k ≤ 15)` | Template ID, text, baseline and incident counts, ratio | Logs agent, single agent |
| `log_examples(template_id, n ≤ 3)` | Raw example lines | Logs agent, single agent |
| `search_logs(pattern, service?, window, k ≤ 10)` | Matching templates with counts. The pattern is a plain substring, not a regex | Logs agent, single agent |

Rules for every tool: about 600 tokens of output at most, deterministic, windows in minutes relative to the alert, readable errors instead of crashes, and descriptions that name signals, never fault types.

### 3. Agents (all built in LangGraph)

- **Single agent:** one agent with all 8 tools.
- **Fixed multi-agent (M2):** a **telemetry agent** (metrics plus traces) and a **logs agent** investigate independently. A **coordinator** merges their answers.
- **Adaptive multi-agent (M3):** the telemetry agent goes first. If the evidence is sufficient and confidence is high, stop. Otherwise the logs agent gets a targeted question, such as "check services X and Y for new error logs in minutes 0 to 5", and the coordinator merges the answers.

**Output (Pydantic schema):** ranked top-5 services, fault type, a self-reported confidence from 0 to 1, an abstain flag, and claims that cite evidence IDs. The top-1 must cite at least one ID; lower ranks may.

**Budget, identical for every agent method:**

| Cap | Value |
| --- | --- |
| LLM calls per case | 10, follow-ups included |
| Tool calls per case | 12 |
| Tokens per LLM call | 16,000 |
| Total tokens per case | Set from the dev pilot (about the 90th percentile of S1's usage), then frozen |
| Follow-up rounds | 2 |

The total cap can't simply be 16,000, because every call resends the prompt and history. The multi-agent methods split the same budget: the coordinator keeps 3 calls, and each specialist gets at most 4 calls and 6 tool calls. The LLM judge's requests are counted separately as evaluator cost.

### 4. Evaluators

**Rule evaluator (plain Python):**

| Check | Question |
| --- | --- |
| C1 Exists | Was this evidence ID returned by a tool in this run, and does it resolve in the store? |
| C2 Right service | Does the evidence belong to the claimed service, or is that service an endpoint of the claimed edge? |
| C3 Real change | Does the sign match the claim, and is the change big enough (z ≥ 3, or log rate ≥ 2× baseline)? |
| C4 Right time | Does the evidence fall within the incident window? |
| C5 Possible path | "A is affected by B" requires that A calls B in the dependency graph |
| C6 Not a victim | Does a service the top-1 calls show an anomaly at least 1 minute earlier and stronger? If so, flag the top-1 as a possible victim |

**From checks to a decision:**
- **Strength** of an item: min(|z|, 10) for metrics and edges, and min(3 × log2(ratio), 10) for log templates. Only the strongest item per signal type counts towards a service, so padding with weak citations doesn't help.
- **Confidence** = support for the top-1 ÷ (support for the top-1 + support for the top-2).
- **Sufficient** = 2 valid items from 2 different signal types, or 1 item with z ≥ 6, with no open C6 flag.
- **Follow-ups:** failed checks become targeted questions from fixed templates, at most 2 rounds.
- **Abstain** if the evidence is still insufficient after 2 rounds, or confidence is below τ. τ is set on dev for each method so that at least 70% of cases get an answer. Methods without an evaluator use the model's self-reported confidence. The ranked list is always returned.

**The three evaluators share one interface:** each takes the same input and returns, for every claim, a verdict (supported, partly supported, unsupported), a reason code and a score.

| Evaluator | How it decides | Cost |
| --- | --- | --- |
| Rules (S2) | C1–C6 and the sufficiency rule | Free |
| LLM judge (S3) | gpt-oss-120b on Groq reads each claim with its cited evidence rows, 5 claims per request. It never sees the agent's reasoning | One request per 5 claims, per round |
| Hybrid (S4) | Rules first. Only claims that pass the rules but can't be settled by them go to the judge: propagation claims, and claims in a borderline band (for example z between 3 and 4.5, tuned on dev) | Judge requests for escalated claims only |

The rules deliberately don't check whether the evidence kind fits the fault type. That is exactly what the indicator hit rate measures, so checking it would let S2 game the metric H1a is scored on. That error type is left to the judge, as the test of meaning.

## Methods compared

| ID | Method | Question |
| --- | --- | --- |
| B0 | Chance (RCAEval `--report-chance`) | What is the floor? |
| B1 | BARO, metrics only, RCAEval code | Classical, one signal |
| B2 | Multi-source BARO, all three signals, RCAEval code | Classical, same data as the agents |
| L0 | One LLM call over a fixed summary, no tools | Is the agent loop needed at all? |
| S1 | Single agent, no evaluator, always 2 "re-check your evidence" rounds | Control: same compute, no checking |
| S2 | Single agent + rules | What do rule checks add? |
| S3 | Single agent + LLM judge | What does an LLM evaluator add? |
| S4 | Single agent + hybrid | Is a hybrid worth it? |
| M2 | Fixed multi-agent + the evaluator chosen on dev | Does splitting the work help? |
| M3 | Adaptive multi-agent + the same evaluator | Does adaptivity cut cost at equal accuracy? |

- **Why S1 always gets 2 rounds:** S2–S4 can use up to 2 evaluator rounds. Giving S1 the maximum means any gain from an evaluator can't come from extra compute.
- **Choosing the evaluator for M2 and M3:** use rules unless the judge or the hybrid beats rules by at least 3 of the 30 dev cases. Thirty cases can't separate small differences, so the default is the free, deterministic option.
- **Fairness:** the same model, temperature 0, tools, output schema, budget and alert time for every LLM method. Each prompt gets at most 3 logged revisions on dev. Every threshold is tuned on dev only. A test checks that no prompt mentions a service name.

## Models

- **Agents: Gemini 3.5 Flash-Lite**, free tier, reported at 10 requests a minute and 500 a day ([source](https://www.scriptbyai.com/gemini-api-free-tier-limits/)). Pilot it against **Gemini 3.1 Flash-Lite** on 10 dev cases: the better one is primary, the other is the backup. Never mix the two within one comparison.
- **Judge: gpt-oss-120b on Groq**, free tier, reported at 1,000 requests and 200,000 tokens a day ([source](https://benchlm.ai/md/free-tier/groq.md)). It comes from a different model family than the agents, so it doesn't share their blind spots.
- **Drift:** run test cases in daily **case blocks**: every method runs on the same cases on the same day, so a model update can't favour one method.
- Check your real limits in AI Studio and the Groq console before Day 2; free-tier limits change often.

## Evaluation

### Metrics

| Metric | Meaning |
| --- | --- |
| **AC@1, AC@3, Avg@5** | Was the true root cause ranked 1st, or in the top 3? Avg@5 is RCAEval's headline metric |
| **Indicator hit rate** | Share of all cases where the top-1 is correct **and** its valid evidence is the right kind for the true fault: a resource metric for CPU, memory, disk and socket faults, latency for DELAY, errors for LOSS. Reported next to citations per case, so a higher rate can't come just from citing more |
| **Citation validity** | Share of cited IDs that pass C1–C4 |
| **Abstention** | Coverage, accuracy when answered, abstention precision, and AURC (the area under the risk–coverage curve) |
| **Cost** | LLM calls, tokens (Gemini and Groq), time, and tokens per correct diagnosis |
| **Evaluator F1** | Precision, recall and F1 at catching claims that are not fully supported, per error type |

Before any results, check that your scorer gives the same Avg@5 as RCAEval's own evaluator on BARO's dev outputs.

### Offline evaluator test (for H1b)

1. **Natural claims:** hand-label 150 claims from S1 runs as supported, partly supported or unsupported, by reading the cited evidence. Label without seeing any evaluator's verdict. 40 come from dev and are used only for tuning. The other 110 come from test runs and are used for results.
2. **Perturbed claims:** take supported test claims and break each in one known way. This gives 100 claims, about 12 per error type.
3. Run all three evaluators on the 210 test claims and compare F1 and requests.

| Error type | Caught by rules? |
| --- | --- |
| Fake evidence ID, wrong service, reversed or overstated change, outside the incident window, impossible propagation, victim blamed | Yes (C1–C6), by design |
| Irrelevant evidence: real evidence of the wrong kind for the fault, such as a CPU spike cited for packet loss | No. This tests meaning |
| Too thin: one weak item behind a confident claim | Partly, through the sufficiency rule |

Rules will win on the first row by construction, and the report says so. The fair tests are the natural claims and the last two rows. The judge is a contestant, so it never grades anything.

### Freeze before testing

When dev work is done, commit the hypotheses, configs, prompts, thresholds and analysis script as `PREREGISTRATION.md` and tag the commit. Then run the test set. The git history shows the analysis wasn't tuned on test results.

### Failure analysis

Tag 30 test failures with one label each: victim blamed, key signal never queried, tool misuse, budget ran out, invalid evidence, schema failure, or genuinely ambiguous. Write up one success, one failure and one correct abstention.

## Roadmap

| Day | Work | Gemini requests | Done when |
| --- | --- | --- | --- |
| 1 | Data, opaque IDs, leakage scan, preprocessing. BARO on dev; check the scorer against RCAEval | 0 | Scorer matches; scan clean |
| 2 | 8 tools with tests, schemas, LLM client, rate limiter, response cache. Model pilot. L0 and S1 on dev. Set the budgets | ~500 | Valid output on ≥ 90% of dev cases |
| 3 | Rule evaluator with tests. Label 40 S1 dev claims and check the rules' verdicts. S2 on dev. M2 smoke test | ~400 | ≥ 90% of rejected claims really are unsupported |
| 4 | LLM judge and hybrid. Tune them on the dev claims. S3 and S4 on dev. Choose the evaluator for M2 and M3 | ~500 | Evaluator chosen |
| 5 | Adaptive graph (M3). M2 and M3 on dev | ~500 | M3 routing threshold set |
| 6 | Last prompt revisions; tune τ for every method | ~500 | Every tuned value logged |
| 7 | **Freeze:** commit `PREREGISTRATION.md` and tag it | ~300 | Tagged |
| 8–16 | Test runs in daily case blocks (about 10 cases a day). BARO on test. Label the 110 test claims and run the offline evaluator test | ~4,400 | All 90 cases done for every method |
| +2–3 | Tables, failure analysis, FastAPI endpoints, README, short report | 0 | `make report` rebuilds every table |

**Quota math.** One test case costs about 49 Gemini requests (L0 1, plus about 8 each for the six agent methods), so the 90 test cases need about 4,400 requests and dev needs about 2,700. If the judge is chosen for M2 and M3, Groq's daily token limit becomes the slowest quota, and the scheduler paces both. Gemini's paid tier with a spending cap would shrink the run phase to a day or two.

## Repo

```text
incident-investigator/
├── investigator/
│   ├── data/          download, opaque IDs, leakage scan
│   ├── preprocess/    log templates, metric z-scores, trace edges
│   ├── store/         DuckDB evidence store, evidence-ID resolver
│   ├── tools/         the 8 tools and budget enforcement
│   ├── agents/        prompts, single agent, specialists, coordinator, graphs
│   ├── evaluators/    rules (C1–C6), LLM judge, hybrid
│   ├── llm/           Gemini and Groq clients, rate limiter, cache
│   └── api/           FastAPI app
├── scoring/           the only package that reads labels
├── experiments/       runner, BARO wrapper, statistics, plots
├── labels/            hand-labelled claims and the labelling guide
├── configs/           one YAML per method
├── tests/
├── results/           run logs (JSONL), tables, plots
├── PREREGISTRATION.md
├── DECISIONS.md
└── Makefile           data · baselines · benchmark · report
```

- **Tests:** label boundary, leakage scan, tools (bounded and deterministic), each check C1–C6, the scorer against hand-computed examples, and a full agent run with a mocked LLM, so CI makes no API calls.
- **Reproducibility:** every request and response is logged. The cache key includes the model version. Each run records its git commit, config hash and model version.
- **API:** `POST /investigations`, `GET /investigations/{id}`, `GET /investigations/{id}/trace`, `GET /incidents`, `GET /health`, plus one static HTML report per investigation.

## Optional extras

Do these only if you have spare days, in this order:

1. **Name-blind test:** rename services to `svc-01`, `svc-02`, and so on, and rerun S2 and M3 on 20 test cases. Does the model read the telemetry, or just guess from names like "payment"?
2. **Repeatability:** rerun S2 three times on 10 dev cases without the cache, to see how much a temperature-0 hosted model varies.
3. **Judge swap:** rerun the offline test with a second Groq model as the judge.
4. **Sock Shop:** no traces, to test graceful degradation.

**If time or quota runs short:** cut the extras first, then prompt revisions from 3 to 2, then the HTML report, then Test B from 30 to 20 cases. **Never cut** the leakage controls, the baselines, Test A, the freeze or the failure analysis.

## Risks

| Risk | What to do |
| --- | --- |
| The free model is weak at tool calling (valid output on under 90% of pilot cases) | Use structured output and simplify the tools, or switch to the backup model and record why |
| The agents score below BARO | Still a valid result. Report it and explain it in the failure analysis |
| Multi-agent is no better than one agent | H2 is two-sided, so this is a finding; the story moves to RQ1 and cost |
| The rule evaluator rejects true claims | Loosen the thresholds on dev, never on test |
| Free-tier limits shrink | Follow the cut order; the cache keeps finished runs |

## Limitations to state up front

- Faults are injected on demo systems, not taken from real incidents.
- The alert time equals the injection time, which is more precise than real alerting.
- Each system has only 5 distinct root-cause services.
- 90 test cases detect only differences of about 14–20 points, and non-inferiority only rules out losses larger than 10 points.
- The results come from one primary model; Test B checks a new system, not a new model.
- One person writes the hand labels.
- The rule evaluator checks consistency, not full meaning.

## Resume bullets

Fill the brackets only with measured numbers. A null result is still a good bullet.

- Built an evidence-grounded incident investigator (LangGraph, Gemini and Groq APIs, DuckDB, FastAPI) that localises root-cause microservices from logs, metrics and traces, with every claim checked against the telemetry before it reaches the report.
- Compared rule-based, LLM-judge and hybrid evidence evaluators offline and inside the agent: \[winner\] caught \[X\]% of unsupported claims at \[Y\]% of the judge's API requests and changed top-1 accuracy by \[Z\] points.
- Ran a pre-registered study on 90 held-out RCAEval incidents comparing single-agent, fixed and adaptive multi-agent designs at an equal budget against BARO baselines: \[X\] vs \[Y\] Avg@5; adaptive routing cut tokens by \[Z\]% within the pre-registered margin.

## Interview questions to prepare

| Question | Short answer |
| --- | --- |
| Why multiple agents? | I didn't assume they help. Two specialists got the same total budget as one agent, and I measured both accuracy and cost. |
| Rules or an LLM judge? | I made the evaluator pluggable and measured both, offline on hand-labelled and deliberately broken claims, and online inside the agent. \[Say which won, where, and at what cost.\] |
| Why don't the rules check whether the evidence fits the fault type? | That is what my indicator hit rate measures; building it into the rules would game the metric. I left it to the judge, as the test of meaning. |
| Isn't the evaluator's gain just extra compute? | No. The no-evaluator control always gets the maximum two re-check rounds. |
| How did you prevent label leakage? | Opaque IDs, labels readable only by the scorer (enforced by a test), a scan for injection artefacts, and configs frozen before any test outcome was opened. |
| Why BARO? | It is the RCAEval authors' own method, with a multi-source version run from their code on the same data, so no one can say I weakened the baseline. |
| Are 90 cases enough? Why a 10-point margin? | They detect differences of about 14–20 points. A 5-point margin would need about 400–600 cases, so I chose 10 and say so. |
| Why free-tier APIs? | It was the constraint, so I designed for it: a quota-aware scheduler, a response cache, a pinned model, and case-blocked runs. |
| What if your method lost? | The analysis was committed before testing, so I'd report it. The aim is to learn when collaboration helps, not to prove that it does. |

## Sources

- [RCAEval repository](https://github.com/phamquiluan/RCAEval): datasets, BARO baselines, evaluation code
- [RCAEval dataset on Hugging Face](https://huggingface.co/datasets/phamquiluan/RCAEval): case layout and labels
- [RCAEval paper](https://arxiv.org/html/2412.17015): systems, fault injection, AC@k definitions, baseline findings
- [Judged Useless, Queried Anyway (2026)](https://alphaxiv.org/abs/2610.06191v1): why the harness, not the agent, decides when to stop
- Free-tier limits, which change often: [Gemini](https://www.scriptbyai.com/gemini-api-free-tier-limits/), [Groq](https://benchlm.ai/md/free-tier/groq.md)
