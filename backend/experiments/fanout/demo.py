"""Local LangGraph experiment. No real websites, models or production data."""
import argparse
import asyncio
import json
from typing import Annotated, TypedDict
from urllib.parse import urldefrag
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, END, StateGraph
from langgraph.types import Send, interrupt, Command
from scoring import compare, decision, replay

ROOT = "https://example.invalid/"
# Immutable fixture store. Two paths lead to the same document, one links back.
PAGES = {
    "docs": ["fees", "review#fees"],
    "comparison": ["review#pricing", "api"],
    "review": ["docs"],
    "api": [],
    "fees": [],
}
FETCHES = []


def merge(old, updates):
    """One immutable evidence record per URL. Reapplying the same update is safe."""
    for url in old.keys() & updates.keys():
        if old[url] != updates[url]:
            raise ValueError(f"Conflicting evidence for {url}")
    return {**old, **updates}


class State(TypedDict):
    evidence: Annotated[dict, merge]
    batch: list[str]
    rounds: int


def plan(state):
    seen = state["evidence"]
    leads = {ROOT+"docs", ROOT+"comparison"}
    for record in seen.values():
        leads.update(record["links"])
    return {"batch": sorted(leads - seen.keys()), "rounds": state["rounds"] + 1}


def dispatch(state):
    return [Send("fetch", {"url": u}) for u in state["batch"]] or END


async def fetch(job):
    url = job["url"]
    key = url.removeprefix(ROOT)
    FETCHES.append(key)
    await asyncio.sleep(0.02 if key == "docs" else 0.001)
    links = [urldefrag(ROOT + link).url for link in PAGES[key]]
    return {"evidence": {url: {"ref": key, "links": links}}}


def review(state):
    if state["rounds"] == 1:
        interrupt({"completed": sorted(state["evidence"])})
    return {}


def build(saver):
    graph = StateGraph(State)
    for node in (plan, fetch, review):
        graph.add_node(node.__name__, node)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", dispatch)
    graph.add_edge("fetch", "review")
    graph.add_edge("review", "plan")
    return graph.compile(checkpointer=saver)


async def phase(saver, thread, action):
    FETCHES.clear()
    graph = build(saver)
    cfg = {"configurable": {"thread_id": thread}}
    if action == "pause":
        result = await graph.ainvoke({"evidence": {}, "rounds": 0, "batch": []}, cfg)
        assert result["__interrupt__"] and sorted(FETCHES) == ["comparison", "docs"]
    else:
        result = await graph.ainvoke(Command(resume=True), cfg)
        assert sorted(FETCHES) == ["api", "fees", "review"]
        assert len(result["evidence"]) == 5
    print(json.dumps({"phase": action, "fetched": sorted(FETCHES),
                      "stored_refs": sorted(r["ref"] for r in result["evidence"].values())}))


def scores():
    keys = [(f"q{i}", "mock") for i in range(5)]
    truth = dict(zip(keys, [True, True, False, False, False]))
    partial = dict(list(truth.items())[:3])
    print(json.dumps({"paired": compare(keys, truth, partial), "target": decision(keys, partial)}))
    for order in [[0,1,2,3,4], [2,3,4,0,1]]:
        print(json.dumps(replay(keys, truth, order)))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--phase", choices=["pause", "resume"])
    parser.add_argument("--thread")
    args = parser.parse_args()
    if args.phase:
        import os
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        if not args.thread:
            parser.error("Set --thread to a fresh ID and reuse it for resume")
        async with AsyncPostgresSaver.from_conn_string(os.environ["DEMO_DB"]) as saver:
            await saver.setup()
            await phase(saver, args.thread, args.phase)
    else:
        saver, thread = InMemorySaver(), str(uuid4())
        for action in ["pause", "resume"]:
            await phase(saver, thread, action)
    if args.phase != "pause":
        scores()


if __name__ == "__main__":
    asyncio.run(main())
