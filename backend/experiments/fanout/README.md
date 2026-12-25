# Shared-check cancellation and recovery

This isolated follow-up to the fan-out experiment tests dependency-aware cancellation, including what happens after a process exits. It uses simulated reads with real LangGraph 1.2.16 and disposable local Postgres, not live model calls, external sites, or the Acyclic runtime.

Two fixed 3-of-5 audits share one slow read. Audit A has already passed; audit B is either tied 2–2 (the shared read is still necessary) or already passed at 3–1 (neither slow read is needed).

| Scenario | Live cancellation | Plain resume: reads retried | Guarded resume: reads retried |
| --- | --- | --- | --- |
| B tied 2–2 | A-only read | A-only + shared | Shared only |
| B passed 3–1 | A-only + shared | A-only + shared | None |

Verified in a local run: 4 total simulated reads retried under plain resume versus 1 under the guard; both audits passed in every run. Both unfinished graph nodes still re-entered on resume. The guard prevents the unnecessary simulated I/O, not node re-entry. The exhaustive decision-rule oracle checked all 19,683 partial states with zero mismatches.

## Reproduce the follow-up

From this directory, use Python 3.12 and uv on Linux as an unprivileged user:

```sh
uv run retry_bench.py
# Dependency-free exhaustive check:
python3 retry_bench.py --logic
```

See [retry_bench.py](retry_bench.py). The script logs each phase as JSON and asserts the expected verdicts, retry sets, and cancellation sets. This is an AI-assisted prototype, not a production integration, a performance benchmark, or evidence about live HTTP cancellation. The fixed binary checks and single coordinator are deliberate constraints.

A possible evaluation task: assess whether agents can identify shared work that can be skipped without changing any decision, and count unnecessary retries separately from answer correctness.

---

# Can missing answers make an audit look better?

Isolated experiment on top of feat/agentic-loop. No changes to the audit runner, no live model calls or external sites. See [the recorded run](trace.jsonl).

1. **Split the work.** LangGraph Send dispatches two simulated page fetches. Both pages link to the same review under different fragments. The test with a plain evidence field reproduces InvalidUpdateError when two workers update it in the same step.
2. **Merge references.** Each worker returns a document ID and outgoing links. A reducer combines updates by URL and rejects conflicting records. Before the next wave the planner removes fragments, merges duplicate leads and skips visited URLs. Four outgoing links produce three fetches. A link back to the first page produces none. No page bodies go into the checkpoint.
3. **Resume.** The graph pauses after the first wave. A new Python process reads the checkpoint from local Postgres using the same thread ID. Only the three new pages are fetched. This tests a clean pause between waves, not a crash mid-request. The planner waits for the slowest worker in each wave. Overlapping waves or multiple schedulers would need a shared claim mechanism with retry and expiry.
4. **Compare fairly.** The separate scoring fixture uses five equally weighted question/engine pairs with two mentions. Drop two misses. Paired before and after rates are both 2/3. Coverage is 3/5. The full rate could be 2/5 through 4/5, so the 60% target remains unresolved. Missing results are unknown. This does not correct bias in which questions finish.
5. **Replay completion order.** With three misses first the target becomes impossible at tick three. With both hits first it takes all five ticks to know. The naive policy checks the available fraction at every tick. Ticks represent simulated arrivals, not wall time. The replay calculates when stopping is safe without cancelling live work.

## Run from this directory

Use a fresh Python 3.12 virtual environment. The last two commands are optional and use the pgserver Linux binaries to start a disposable local database. Run as an unprivileged user.

```sh
python -m pip install langgraph==1.2.16
python -m unittest -v
python demo.py
python -m pip install pgserver==0.1.4 langgraph-checkpoint-postgres==3.2.0 'psycopg[binary]==3.3.6'
python restart.py
```

The graph and scoring fixtures run independently. The tests cover all 243 partial five-result panels and 720 ordered replays. The stopping rule applies only to a fixed, known panel of binary outcomes, not unbounded research.
