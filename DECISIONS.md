# Decisions

## Data
- Data comes from the Hugging Face Parquet copy of RCAEval (`phamquiluan/RCAEval`), not the Zenodo zips.
- Case folders are renamed to random IDs (`c12345`, seed 42). Labels live only in `data/cases.parquet`, read only by `scoring/`.
- `re2tt_ts-auth-service_cpu_1` (Test B) has no logs file. It stays in the set; tools report logs as missing.

## Leakage scan
- Search terms match word starts (`inject` also catches `injected`), a bit stricter than whole words.
- Two hits were reviewed and allowed: Spring's `... with root cause` error text and the truncated logger name `...faultConfiguringBeanFactoryPostProcessor`. No injection traces found.

## Preprocessing
- Metrics: per-minute mean, robust z against every second of the 12 pre-alert minutes (median, 1.4826 × MAD; falls back to std, then 1). z capped at ±100.
- Metric kind comes from the name suffix: cpu, mem, diskio→disk, socket, latency-50/90→latency, error; workload→other.
- Logs: every token containing a digit is masked to `<*>` before Drain3 (default settings). Level is guessed from words (error/exception/fail/fatal/severe → error, warn → warn).
- Traces: caller = parent span's service. `frontendservice` is renamed to `frontend` to match metrics and logs. Edge z-scores use the 12 pre-alert minutes as the baseline.
- Trace status codes are all 0 (Online Boutique) or missing (Train Ticket), so trace error rates are almost always 0. Latency is the useful trace signal.
- Online Boutique traces cover 7 of 12 services; Train Ticket traces cover 27 of 64.

## Tools
- `dependency_graph` returns the call map without evidence IDs; with IDs it would pass 1,000 tokens on Train Ticket. Edge evidence comes from `edge_stats`.
- `list_services` shows signals as letters (m, l, t) to stay small on Train Ticket's 68 services.
- Log template text is shown without the Java `<*> <*> INFO <*> ---` prefix and cut to 70 characters; the level is its own field.
- Log templates are ranked by the size of the change in either direction, so a service going quiet ranks as high as a new error. A template never seen before counts as one line per 12 minutes.
- Worst-case outputs on Train Ticket are about 660–670 tokens (rough estimate, characters / 4), slightly over the 600 target, accepted to avoid hiding rows.

## Models and scope (changed from the roadmap)
- Deadline cut to 3–4 days, so free Gemini (about 500 requests a day) was too slow. Mistral's free API refused every model (no active subscription).
- Agents run on NVIDIA's hosted API (build.nvidia.com, free, about 40 requests a minute reported, no published daily cap).
  Model: `minimaxai/minimax-m3.1-flash` (Mistral Large 4 was tried first, see below). GLM 5.3 Flash and Kimi K3.1 Pro timed out in a smoke test. One model for every method, never mixed within a comparison.
- Judge stays `openai/gpt-oss-120b` on Groq free (30 rpm, 1K rpd, 8K tpm, 200K tokens a day), a different family from the agents.
- Mistral Large 4 writes a hidden reasoning step before answering that cannot be switched off. On the real incident prompt every call timed out (180 s, 5 tries), so agents use MiniMax M3.1 Flash instead (about 15–80 s a call, valid answers on the first dev cases). `max_tokens` is 4000 to leave room for its reasoning.

## Agents
- S1 is a plain Python loop instead of LangGraph: same behaviour (model → tools → model), fewer moving parts.
- Budget per case: 10 LLM calls, 12 tool calls. The model is told the tool budget; extra tool calls in one reply get a "tool budget used up" error. On the last allowed call tools are turned off so it must answer.
- After a valid answer S1 is asked twice to re-check its evidence; an invalid answer gets the validation error back and one more try.
- Empty-string tool arguments (e.g. `"service": ""`) are treated as not given.

## Prompt revisions (at most 3, dev only)
- v0: first prompt. Results kept in `results/prompt_v0/`.
- v1: added "Each claim must state an anomaly that supports suspecting that service; do not add claims that only rule services out." Reason: S1 wrote true ruling-out claims ("latency was unchanged"), which the rule evaluator would mark unsupported because every claim is checked as an anomaly.

## Evaluators
- Evidence IDs with windows before the alert (`...:-12-11`) did not parse; fixed in `parse_id` before any evaluation, with a test.
- Core study: all methods on dev and Test A. Test B, the HTML report and the optional extras are dropped; about 40–60 hand-labelled claims instead of 150.

## Baselines
- B1 (BARO) and B2 (multi-source BARO) copy RCAEval's `main.py` exactly: drop `_latency-50`, ffill, 600 metric rows and 40 log/trace bins each side of the alert, `dk_select_useful=False`. This keeps `redis_diskio`, which often ranks first; we report that as is rather than weaken the baseline.
- Log and trace series for B2 are built with RCAEval's own `derive.log_series` and `derive.trace_series`.
- Our scorer matches RCAEval's `Evaluator` on BARO and multi-source BARO dev outputs (Avg@5 0.760 and 0.747).
- S2 and S3 share one loop (S1's loop with a reviewer). After each valid answer the evaluator runs; failed checks become fixed-template feedback, and the loop stops early when nothing fails. A run is marked abstaining if the model abstains or the final answer is not sufficient (the confidence threshold τ is applied later, on dev).
- The ranked list is always scored; abstaining is recorded separately (as the roadmap says).
- LLM judge: gpt-oss-120b on Groq, default reasoning, JSON output, 5 claims per request. It sees each claim with the stored facts behind its cited ids ("NOT FOUND" for ids no tool returned) and never the agent's reasoning. It also checks that the evidence kind fits the fault type, which the rules leave out on purpose.
- Judge decision: a claim's score counts unless it is unsupported; confidence = best score of the top service / (that + best score of the second); sufficient = the top service has at least one supported claim. Judge tokens are counted once per distinct answer checked.
- The judge's instructions say a true statement that something was normal does not support a claim, matching prompt v1.
- NVIDIA 504 (gateway timeout) is retried like 502/503.
- Hybrid (S4): rules first. A claim goes to the judge only if it passed the rules and is a propagation claim (names another traced service) or its strongest valid item is borderline (strength below 4.5). The judge's verdict replaces the rules' for those claims; a claim it rejects no longer counts as support. Rule-rejected claims never reach the judge. On six old S1 answers, 10 of 41 claims were escalated.

## Multi-agent
- Specialists reuse the S1 loop with a tool subset, no re-check rounds, 4 LLM calls and 6 tool calls each. Telemetry: list_services, dependency_graph, top_anomalous_metrics, metric_summary, edge_stats. Logs: list_services, top_log_templates, search_logs, log_examples.
- The coordinator has no tools and 3 calls: it merges the specialists' JSON reports, then gets up to 2 evaluator feedback rounds. Check C1 sees the specialists' tool results.
- M2 always runs both specialists. M3 runs telemetry first and stops if its answer is sufficient with confidence >= 0.7 (routing threshold, to be tuned on dev); otherwise the logs specialist is asked to check telemetry's top two suspects, then the coordinator merges.
- Both take the evaluator as a parameter; rules by default until the dev comparison picks one.
- Prompt v1 vs v0 on dev: L0 AC@1 0.80 vs 0.87, S1 0.77 vs 0.87 (2 and 3 cases). Kept v1: two overlapping S1 runs gave different rankings on 5 of 8 identical cases, so MiniMax is not repeatable even at temperature 0, and differences of a few cases are within run-to-run noise. Every method uses v1.
- The runner skips writing a case that is already in the results file (two overlapping runs once wrote 8 duplicates; the first copy was kept).

## Claim labels
- The 40 dev claims in `labels/claims_to_label.csv` (random sample of the 148 S1 prompt-v1 claims, seed 0) were labelled by the author following `labels/README.md`, looking only at the evidence numbers and not at the rule or judge verdicts.
- Borderline rule used while labelling: evidence whose change started before the alert is `partly` if the incident change is very large, otherwise `unsupported`; evidence cited only as a "normal" comparison makes a claim `partly`.
- Result: 25 supported, 10 partly, 5 unsupported. Rules vs labels: precision 0.88 (15 of 17 flagged claims are weak), recall 1.00, exact agreement 0.88. The two false rejections are a "stayed normal" comparison and an onset taken from a pre-alert dip instead of the spike. The precision target (>= 0.90) is just missed; thresholds were not changed.
- Claim test with the judge: claims are sent in groups of up to 5 from the same case and fault (the judge's normal batch size), to fit the Groq daily quota. For H1b, the hybrid's share of judge requests is measured as the share of claims it sends to the judge.

## Train Ticket extension
- Some Train Ticket trace rows have no duration, stored as a nullable integer that RCAEval's `trace_series` cannot convert. Durations are cast to float first, which is how RCAEval's own CSV loading stores them; Online Boutique results are unchanged.
- Multi-source BARO cannot score a case whose logs start only after the fault (no pre-fault window for RCAEval's scaler), e.g. c28301. Such a case gets an empty ranking and counts as wrong.

- Train Ticket repetitions 2 and 3 were added with `investigator/data/add_train_ticket.py` (new IDs, seed 43). The leakage scan was clean. After preprocessing and rebuilding the store, the 120 old cases had exactly the same rows and Test A scores did not change.
- The internet dropped on the night of Dec 3; one S2 request hung for about 10 hours. A retry loop reran failed cases until every method had all 90. Cases where the model gave no valid answer were kept as "no answer", not rerun.
- The Groq daily cap in the client can be raised with `GROQ_TPD`. Groq's real limit is a rolling 24 hours, so the local per-day counter was too strict; Groq itself refuses when the limit is reached.
- S1 vs S2 accuracy was not a planned test. It is reported as exploratory because it was the largest gap on Train Ticket (14 cases right for S1 and wrong for S2, none the other way).

## Test A runs
- The laptop slept on the night of Dec 2, which stalled the Test A runs. They were restarted on Dec 3 with a keep-awake script; finished cases were kept and cached replies reused.
