# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "langgraph==1.2.16", "langgraph-checkpoint-postgres==3.2.0",
#   "psycopg[binary]==3.3.6", "pgserver==0.1.4",
# ]
# ///
"""Should the shared check run again?

Linux, as a non-root user: uv run retry_bench.py
Logic only, no dependencies: python3 retry_bench.py --logic

Two overlapping panels need only a 3-of-5 verdict. Seven answers reach Postgres
while two simulated reads remain live. Crash the graph process and resume it in
a fresh process. Log node entries separately from actual mock read attempts.
The live control cancels the same unnecessary reads without a crash.
No model calls, outgoing HTTP, existing database, or Acyclic service is used.
"""
import asyncio
import itertools
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated, TypedDict

PANELS = {"A": ("a1", "a2", "a3", "private", "shared"),
          "B": ("b1", "b2", "b3", "b4", "shared")}
KEYS = sorted(set().union(*PANELS.values()))
SLOW = {"private", "shared"}
CASES = ("split", "settled")
CRASH = 86


# Unchanged decision function from Anish Yenduri's Zeteum experiment.
# https://github.com/anish-yen/visibility-next/blob/0fdbdf48adf6fcdd83642f6fd75acc28fdab5487/backend/experiments/fanout/scoring.py
def decision(panel, answers, target=Fraction(3, 5)):
    """Only certify a threshold if every completion gives the same decision."""
    if not panel or len(set(panel)) != len(panel):
        raise ValueError("Need a nonempty panel of unique keys")
    hits = sum(answers.get(k) is True for k in panel)
    missing = sum(answers.get(k) is None for k in panel)
    if Fraction(hits, len(panel)) >= target:
        return "met"
    if Fraction(hits + missing, len(panel)) < target:
        return "missed"
    return "unresolved"


def verdicts(seen):
    return {name: decision(panel, seen) for name, panel in PANELS.items()}


def needed(seen):
    """Union of missing checks across undecided consumers. No access to truth."""
    return {key for panel in PANELS.values() if decision(panel, seen) == "unresolved"
            for key in panel if seen.get(key) is None}


def verify_logic():
    """Brute-force oracle. Does flipping only this missing bit ever change a verdict?"""
    def full(values):
        return tuple(sum(values[k] for k in group) >= 3 for group in PANELS.values())

    count = 0
    for state in itertools.product((None, False, True), repeat=len(KEYS)):
        seen = {k: bit for k, bit in zip(KEYS, state) if bit is not None}
        missing = sorted(set(KEYS) - seen.keys())
        outcomes = {bits: full({**seen, **dict(zip(missing, bits))})
                    for bits in itertools.product((False, True), repeat=len(missing))}
        relevant = {k for i, k in enumerate(missing)
                    if any(not bits[i] and result != outcomes[bits[:i] + (True,) + bits[i+1:]]
                           for bits, result in outcomes.items())}
        assert needed(seen) == relevant, (seen, relevant)
        for label, results in zip(verdicts(seen).values(), zip(*outcomes.values())):
            expected = "met" if all(results) else "missed" if not any(results) else "unresolved"
            assert label == expected
        count += 1
    emit(phase="logic", partial_states=count, mismatches=0)


def emit(**event):
    print(json.dumps(event, sort_keys=True), flush=True)


def merge(left, right):
    if any(left[k] != right[k] for k in left.keys() & right.keys()):
        raise ValueError("Inconsistent result for an immutable check")
    return left | right


class State(TypedDict):
    answers: Annotated[dict, merge]


async def exercise(saver, case, policy, phase):
    from langgraph.graph import START, END, StateGraph
    from langgraph.types import Send

    # The fixture differs in exactly one observation, b3. Only mock_read sees it.
    async def mock_read(key):
        reads.add(key)
        if key in SLOW and phase != "resume":
            waiting[key] = asyncio.current_task()
            if len(waiting) == len(SLOW):
                started.set()
            await proceed.wait()
        return key not in {"private", "b4"} and (key != "b3" or case == "settled")

    async def worker(job):
        key = job["key"]
        assert key not in entered, ("duplicate node", key)
        entered.add(key)
        if phase == "resume" and policy == "guard" and key not in retry:
            return {"answers": {}}
        io = asyncio.create_task(mock_read(key))
        try:
            return {"answers": {key: await io}}
        except asyncio.CancelledError:
            if key not in cancel_requested or asyncio.current_task().cancelling():
                raise
            cancelled.add(key)
            return {"answers": {}}

    def fan_out(_):
        return [Send("read", {"key": key}) for key in KEYS]

    entered, reads, cancelled, cancel_requested = set(), set(), set(), set()
    waiting, retry = {}, set()
    started, proceed = asyncio.Event(), asyncio.Event()
    graph = StateGraph(State)
    graph.add_node("read", worker)
    graph.add_conditional_edges(START, fan_out)
    graph.add_edge("read", END)
    app = graph.compile(checkpointer=saver)
    config = {"configurable": {"thread_id": f"{case}-{policy}"}}
    tag = dict(case=case, policy=policy, phase=phase)

    if phase == "resume":
        # The latest snapshot includes durable mid-step writes on this version.
        # The graph may re-enter both nodes. The guard is before their read.
        seen = (await app.aget_state(config)).values["answers"]
        assert set(seen) == set(KEYS) - SLOW
        retry = needed(seen)
        before = verdicts(seen)
        assert before == {"A": "met", "B": "unresolved" if case == "split" else "met"}
        final = await app.ainvoke(None, config)
        assert entered == SLOW, entered
        assert reads == (SLOW if policy == "plain" else retry), reads
        emit(**tag, before=before, reentered=sorted(entered), retried=sorted(reads),
             after=verdicts(final["answers"]))
    else:
        seen = {}
        async for piece in app.astream({"answers": {}}, config, stream_mode="updates"):
            seen.update(piece["read"]["answers"])
            if proceed.is_set() or set(seen) != set(KEYS) - SLOW:
                continue
            await started.wait()
            # A stream event alone is not a durability guarantee. Put a barrier at
            # the specific failure point we want to test, before cancelling any I/O.
            while (await app.aget_state(config)).values.get("answers", {}) != seen:
                await asyncio.sleep(0.005)
            retry = needed(seen)
            if phase == "crash":
                assert reads == set(KEYS) and all(not t.done() for t in waiting.values())
                emit(**tag, persisted=seen, in_flight=sorted(waiting), before=verdicts(seen))
                os._exit(CRASH)  # Only the disposable child. No graph cleanup.
            cancel_requested.update(SLOW - retry)
            for key in cancel_requested:
                waiting[key].cancel()
            proceed.set()
        final = (await app.aget_state(config)).values
        assert reads == set(KEYS) and cancelled == SLOW - retry
        emit(**tag, cancelled=sorted(cancelled), after=verdicts(final["answers"]))

    assert retry == ({"shared"} if case == "split" else set())
    assert verdicts(final["answers"]) == {"A": "met", "B": "met"}


async def child(case, policy, phase):
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    async with AsyncPostgresSaver.from_conn_string(os.environ["RETRY_TEST_DB"]) as saver:
        await saver.setup()
        await asyncio.wait_for(exercise(saver, case, policy, phase), timeout=15)


def run():
    """Create one disposable Postgres cluster. Use only password-protected loopback."""
    if os.geteuid() == 0:
        raise SystemExit("Run as a normal user. Postgres refuses to initialize as root.")
    pg = Path(find_spec("pgserver").origin).parent / "pginstall/bin"
    with tempfile.TemporaryDirectory(dir="/tmp") as folder:
        root = Path(folder)
        password = secrets.token_hex(24)
        (root / "pw").write_text(password + "\n")
        data = root / "data"
        subprocess.run([pg / "initdb", "-D", data, "-U", "runner", "-E", "UTF8",
                        "--no-locale", "-A", "scram-sha-256", "--pwfile", root / "pw"],
                       stdout=subprocess.DEVNULL, check=True)
        ctl = [pg / "pg_ctl", "-s", "-D", data, "-w"]
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        opts = f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''"
        proc = subprocess.run(ctl + ["-l", root / "db.log", "-o", opts, "start"])
        if proc.returncode:
            raise RuntimeError((root / "db.log").read_text())
        try:
            env = dict(os.environ, LANGSMITH_TRACING="false", LANGCHAIN_TRACING_V2="false",
                       RETRY_TEST_DB=(f"host=127.0.0.1 port={port} dbname=postgres "
                                      f"user=runner password={password}"))
            for case in CASES:
                for policy, phase in [("plain", "crash"), ("plain", "resume"),
                                      ("guard", "crash"), ("guard", "resume"), ("live", "live")]:
                    result = subprocess.run([sys.executable, __file__, case, policy, phase],
                                            env=env, timeout=35)
                    if result.returncode != (CRASH if phase == "crash" else 0):
                        raise RuntimeError((case, policy, phase, result.returncode))
        finally:
            subprocess.run(ctl + ["stop", "-m", "fast"], check=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    if len(sys.argv) == 4 and "RETRY_TEST_DB" in os.environ:
        asyncio.run(child(*sys.argv[1:]))
    elif sys.argv[1:] == ["--logic"]:
        verify_logic()
    elif len(sys.argv) == 1:
        verify_logic()
        run()
    else:
        raise SystemExit("Usage: uv run retry_bench.py [--logic]")
