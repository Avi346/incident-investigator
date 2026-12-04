# Incident Investigator

LLM agents that look at an incident in a microservice system (metrics, logs and traces) and name the service that caused it. Every claim an agent makes has to cite evidence IDs, and separate evaluators check whether that evidence really supports the claim.

The study compares a few agent designs and three ways of checking evidence. The plan, hypotheses and tests were written down and tagged in git before any test result was looked at (`PREREGISTRATION.md`, tags `freeze` and `freeze-tt`). All results are reported, including the ones that did not go the expected way.

## Data

RCAEval RE2 from Hugging Face (`phamquiluan/RCAEval`):

- Dev: Online Boutique, repetition 1, 30 cases. Only these were used for prompts and thresholds.
- Test A: Online Boutique, repetitions 2 and 3, 60 cases (12 services).
- Test B: Train Ticket, all repetitions, 90 cases (64 services). Nothing was tuned on it.

Six fault types: cpu, mem, disk, socket, delay, loss. Case folders get random IDs, and the agents never see the labels. A scan checks the data for text that gives the answer away.

## Methods

| Name | What it does |
| --- | --- |
| BARO | Classic statistical baseline from RCAEval, metrics only |
| Multi-source BARO | Same, with logs and traces |
| L0 | One LLM call over a fixed summary of the incident |
| S1 | One agent with 8 tools, up to 10 calls, asked to re-check its answer twice |
| S2 | S1 plus feedback from a rule checker |
| S3 | S1 plus feedback from an LLM judge (Test A only) |
| S4 | S1 plus a hybrid: rules first, the judge only for unclear claims |
| M2 | A telemetry agent and a logs agent, then a coordinator that merges them, with rule feedback |
| M3 | Telemetry agent first; the logs agent is only asked if the answer is weak |

Agent model: MiniMax M3.1 Flash on NVIDIA's free API. Judge: gpt-oss-120b on Groq.

The rule checker runs six checks on each claim: the evidence ID was really returned by a tool, it belongs to the claimed service, it shows a real change in the stated direction, the change started after the alert, a call path exists to any other service named, and the service is not just a victim of something downstream.

## Results

Top-1 accuracy (AC@1) and how many cited evidence IDs were valid:

| | AC@1 Online Boutique | AC@1 Train Ticket | AC@1 all 150 | Valid citations (Train Ticket) | Tokens per case (Train Ticket) |
| --- | --- | --- | --- | --- | --- |
| BARO | 0.15 | 0.67 | 0.46 | - | - |
| Multi-source BARO | 0.18 | 0.69 | 0.49 | - | - |
| L0 | 0.85 | 0.77 | 0.80 | 0.96 | 9.6K |
| S1 | 0.78 | 0.88 | 0.84 | 0.54 | 52K |
| S2 | 0.77 | 0.72 | 0.74 | 1.00 | 44K |
| S3 | 0.77 | - | - | - | - |
| S4 | 0.77 | 0.72 | 0.74 | 0.99 | 45K |
| M2 | 0.83 | 0.60 | 0.69 | 0.98 | 33K |
| M3 | 0.83 | 0.69 | 0.75 | 0.90 | 26K |

Full tables are in `results/` (`metrics_test_a.txt`, `metrics_test_b.txt`, `stats_*.txt`, `breakdown_*.txt`, `h1b.txt`).

### Hypotheses (150 cases pooled)

| | Hypothesis | Result |
| --- | --- | --- |
| H1a | Rule feedback (S2) finds better evidence than S1 | Not supported. 0.65 vs 0.67, p = 0.45 |
| H1b | The hybrid checker is within 10 F1 points of the best single checker and uses at most 40% of the judge's requests | Supported. 0.6 points below rules, 18% of claims sent to the judge, p < 0.001 |
| H1c | S2 and S4 differ | No. Both 0.74, p = 1.0 |
| H2 | M2 and S2 differ | Not significant pooled (0.69 vs 0.74, p = 0.30). On Train Ticket alone M2 is worse (0.60 vs 0.72, p = 0.035) |
| H3 | M3 is no more than 10 points worse than M2 and at least 25% cheaper | Not supported. M3 was more accurate (+5 points) but only 12.5% cheaper |

On the 88-claim test set, rules and judge are about as good overall (F1 0.92 and 0.91), but they miss different things. Rules never catch evidence of the wrong kind for the fault (0 of 8), the judge catches all of them. Rules catch all the broken IDs, wrong services, reversed directions and impossible paths.

## Conclusions

1. LLM agents beat BARO by a wide margin on Online Boutique (about 0.8 vs 0.15), where BARO keeps blaming `redis`. On Train Ticket the gap is small (0.67 vs 0.72 to 0.88).

2. A strict evidence checker makes citations honest but can talk the agent out of a correct answer. This was not a planned test, but it is the clearest result: S1 beats S2 on accuracy, 0.84 vs 0.74 over 150 cases (p < 0.001). On Train Ticket there were 14 cases where S1 was right and S2 was wrong, and none the other way. In most of them the agent cited the right service's metric over the whole window, the checker said the change started before the alert (Train Ticket metrics are noisy before the fault), and the agent dropped the right service. Half of these were disk faults. On Online Boutique, with quieter metrics, this barely happened.

3. Rules, judge and hybrid gave the same final accuracy. The hybrid keeps the judge's cost low (18% of claims) without losing F1, but it also keeps the rules' blind spot for wrong-kind evidence.

4. Splitting the work between specialist agents did not help. It worked well on the small system and worse on the big one. M2 often blamed the same wrong service (`ts-order-other-service`, 9 cases).

5. The simplest method is hard to beat on cost. L0 makes one call, uses about a fifth of the tokens of the tool agents, and is within 4 points of the best method over all 150 cases.

6. Delay and loss faults are the hardest for every method.

## Limitations

- 150 paired cases can show differences of roughly 12 points or more. Smaller gaps are reported as inconclusive, not as "no difference".
- One agent model. MiniMax is not fully repeatable even at temperature 0, and each case was run once.
- The checker thresholds were set on Online Boutique. Finding 2 shows they do not carry over well to a noisier system.
- The evaluator test uses 40 labelled claims plus 48 broken copies, not a large labelled set.
- S3 was left out on Train Ticket because of the judge's free daily quota.

## Running it

Python 3.13. Put `NVIDIA_API_KEY` and `GROQ_API_KEY` in a `.env` file.

```
pip install -r requirements.txt

python -m investigator.data.download
python -m investigator.data.ids
python -m investigator.data.add_train_ticket
python -m investigator.data.add_train_ticket --merge
python -m investigator.data.leakage
python -m investigator.preprocess.metrics
python -m investigator.preprocess.traces
python -m investigator.preprocess.logs
python -m investigator.store.build

python -m experiments.run_agents test_a s2 4      # split, method, parallel cases
python -m experiments.baro test_a baro
python -m experiments.claim_test --judge
python -m experiments.progress                    # how far the runs are

python -m scoring.metrics dev                     # sets the abstention thresholds
python -m scoring.metrics test_b
python -m scoring.stats test_a+test_b
python -m scoring.breakdown test_b
python -m scoring.h1b

pytest
```

LLM replies are cached in `data/llm_cache`, so rerunning a finished case costs nothing.

## Files

- `investigator/` data loading, preprocessing, evidence store, tools, agents, evaluators, LLM client
- `experiments/` runners for agents, baselines and the claim test
- `scoring/` the only code that reads the labels: metrics, statistics, breakdowns
- `results/` raw run outputs and result tables
- `labels/` the hand-labelled claims
- `PREREGISTRATION.md` the frozen plan
- `DECISIONS.md` every choice and change made along the way
