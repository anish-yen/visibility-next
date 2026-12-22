import unittest
from typing import TypedDict
from unittest.mock import patch

from langgraph.errors import InvalidUpdateError
from langgraph.checkpoint.memory import InMemorySaver
import demo


class PlainState(TypedDict):
    evidence: dict
    batch: list[str]
    rounds: int


class GraphTests(unittest.IsolatedAsyncioTestCase):
    async def test_plain_field_reproduces_conflict(self):
        with patch.object(demo, "State", PlainState):
            with self.assertRaisesRegex(InvalidUpdateError, "evidence"):
                await demo.phase(InMemorySaver(), "plain", "pause")

    async def test_merged_and_resumed(self):
        saver = InMemorySaver()
        for action in ("pause", "resume"):
            await demo.phase(saver, "merged", action)

    def test_conflicting_records(self):
        with self.assertRaises(ValueError):
            demo.merge({"url": "old"}, {"url": "different"})
