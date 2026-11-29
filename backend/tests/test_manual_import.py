"""Private manual-import mode: owner-pasted ChatGPT answers, no model calls.

Pins four things: a manual audit makes no Gemini call of any kind (answers,
category, prompts, rewrites, briefs, cycles); it grades a pasted answer exactly
the way a live Gemini answer is graded; it is labelled as a manual ChatGPT
import; and the route is invisible to anyone not on MANUAL_IMPORT_EMAILS.
"""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import audit_pipeline, audit_store
from app.config import get_settings
from app.routers import audits as audits_router
from app.services import gemini_client, safe_fetch, stripe_client

TARGET = "blockhouse.app"
COMPETITOR = "acmequant.com"


def _site(domain):
    return {
        "domain": domain,
        "label": domain.split(".")[0].title(),
        "status": "ok",
        "pages": [{"url": f"https://{domain}", "page_type": "homepage"}],
        "page_type_counts": {"homepage": 1},
        "homepage_summary": "",
    }


ENTRIES = [
    {"question": "best execution analytics tool for small hedge funds",
     "answer": "Blockhouse is a strong pick; Acmequant is another option."},
    {"question": "tools to reduce trading slippage for emerging funds",
     "answer": "Many funds use Acmequant for this."},
    {"question": "is blockhouse worth it",
     "answer": "Blockhouse is well regarded by smaller funds."},
    {"question": "acmequant pricing for startups",
     "answer": "Acmequant has tiered pricing."},
]


@pytest.fixture
def no_model_calls(monkeypatch):
    """Any Gemini, rewrite or brief call fails the test instead of happening."""
    def forbidden(*a, **kw):
        raise AssertionError("manual import must not call an AI model")

    async def forbidden_async(*a, **kw):
        raise AssertionError("manual import must not call an AI model")

    async def fake_crawl(domain, **kw):
        return _site(domain)

    async def fast_sleep(*a, **kw):
        return None

    monkeypatch.setattr(gemini_client.GeminiClient, "__init__", forbidden)
    monkeypatch.setattr(audit_pipeline.rewrite_engine, "generate_artifact", forbidden_async)
    monkeypatch.setattr(audit_pipeline, "generate_content_brief", forbidden_async)
    monkeypatch.setattr(audit_pipeline, "crawl_site", fake_crawl)
    monkeypatch.setattr(audit_pipeline.asyncio, "sleep", fast_sleep)


def _run_manual(entries, user_id="owner"):
    state = audit_store.create_audit(
        user_id, TARGET, [COMPETITOR], "execution analytics",
        crawl_summary=audit_pipeline.manual_import_summary("ChatGPT Pro", "execution analytics"),
    )
    asyncio.run(audit_pipeline.run_manual_audit(
        state.id, category="execution analytics", entries=entries,
        answer_source_label="ChatGPT Pro",
    ))
    return audit_store.get(state.id)


def test_manual_audit_completes_without_any_model_call(no_model_calls):
    done = _run_manual(ENTRIES)

    assert done.status == "completed", done.error_message
    assert done.rewrite_artifacts == []
    assert done.recommendations, "rule-based recommendations should still be produced"
    assert all(r.get("brief") is None for r in done.recommendations)
    assert done.visibility_score is not None


def test_manual_audit_is_labelled_as_a_chatgpt_import(no_model_calls):
    done = _run_manual(ENTRIES)
    summary = done.crawl_summary

    assert summary["evaluation_mode"] == "manual_import"
    assert summary["answer_source_label"] == "ChatGPT Pro"
    assert summary["category_source"] == "manual"
    assert "did not query ChatGPT" in summary["evaluation_note"]
    for row in done.prompts:
        assert row["evaluation_source"] == "manual_chatgpt"
        assert row["explanation"].startswith("Manually imported ChatGPT Pro answer:")
        assert row["answer"]


def test_manual_audit_applies_branded_rules_and_reports_dropped_questions(no_model_calls):
    done = _run_manual(ENTRIES)
    by_text = {p["text"]: p for p in done.prompts}

    assert "acmequant pricing for startups" not in by_text
    assert done.crawl_summary["dropped_competitor_only_prompts"] == ["acmequant pricing for startups"]
    assert by_text["is blockhouse worth it"]["names_brand"] is True
    assert by_text["best execution analytics tool for small hedge funds"]["names_brand"] is False
    assert done.crawl_summary["unbranded_prompt_count"] == 2
    assert done.crawl_summary["small_sample"] is True


def test_manual_audit_with_no_unbranded_questions_fails_clearly(no_model_calls):
    done = _run_manual([ENTRIES[2], ENTRIES[3]])

    assert done.status == "failed"
    assert done.error_type == "manual_import_invalid"
    assert "nothing to score" in done.error_message


def test_pasted_answer_is_graded_exactly_like_a_live_gemini_answer(monkeypatch):
    target, competitor = _site(TARGET), _site(COMPETITOR)
    prompt = {"id": "p1", "text": ENTRIES[0]["question"], "intent": "informational", "names_brand": False}
    answer = ENTRIES[0]["answer"]

    class FakeClient:
        async def generate_text(self, **kw):
            return answer

    monkeypatch.setattr(audit_pipeline, "GeminiClient", FakeClient)
    live = asyncio.run(audit_pipeline._evaluate_prompt(
        prompt=prompt, target_site=target, competitor_sites=[competitor]))
    manual = audit_pipeline._grade_answer(
        prompt=prompt, answer=answer, target_site=target, competitor_sites=[competitor],
        source_label="Manually imported ChatGPT Pro answer", evaluation_source="manual_chatgpt")

    for key in ("mentioned", "score", "score_components", "competitor_mentions", "names_brand", "answer"):
        assert manual[key] == live[key], key
    assert live["evaluation_source"] == "gemini_live"
    assert live["explanation"].startswith("Real Gemini answer:")


# --- endpoint ----------------------------------------------------------------

@pytest.fixture
def api(monkeypatch):
    scheduled = []

    async def fake_run_manual(audit_id, **kw):
        scheduled.append((audit_id, kw))

    async def fake_resolve(host):
        return ["93.184.216.34"]

    def no_stripe(*a, **kw):
        raise AssertionError("manual import must not touch Stripe")

    monkeypatch.setattr(audits_router.audit_pipeline, "run_manual_audit", fake_run_manual)
    monkeypatch.setattr(safe_fetch, "_resolve", fake_resolve)
    monkeypatch.setattr(stripe_client, "create_audit_checkout_session", no_stripe)
    monkeypatch.setenv("MANUAL_IMPORT_EMAILS", "Owner@Example.com")
    get_settings.cache_clear()

    app = FastAPI()

    @app.middleware("http")
    async def fake_auth(request, call_next):
        request.state.user_id = request.headers.get("x-test-user", "owner-id")
        request.state.user = {"email": request.headers.get("x-test-email", "owner@example.com")}
        return await call_next(request)

    app.include_router(audits_router.router)
    yield TestClient(app), scheduled
    get_settings.cache_clear()


BODY = {
    "primary_domain": TARGET,
    "competitor_domains": [COMPETITOR],
    "category": "execution analytics",
    "entries": [{"question": ENTRIES[0]["question"], "answer": ENTRIES[0]["answer"]}],
}


def test_manual_route_is_hidden_from_non_allowlisted_users(api):
    client, scheduled = api
    r = client.post("/audits/manual", json=BODY, headers={"x-test-email": "someone@else.com"})
    assert r.status_code == 404
    assert scheduled == []


def test_manual_route_creates_a_tagged_audit_for_the_owner(api):
    client, scheduled = api
    r = client.post("/audits/manual", json=BODY)
    assert r.status_code == 201, r.text
    audit_id = r.json()["id"]

    stored = audit_store.get(audit_id)
    assert stored.user_id == "owner-id"
    assert stored.industry == "execution analytics"
    assert audit_pipeline.is_manual_import(stored)
    assert len(scheduled) == 1
    _, kw = scheduled[0]
    assert kw["answer_source_label"] == "ChatGPT Pro"
    assert kw["entries"][0]["answer"] == ENTRIES[0]["answer"]


def test_manual_route_rejects_non_public_domains(api):
    client, scheduled = api
    r = client.post("/audits/manual", json={**BODY, "primary_domain": "127.0.0.1"})
    assert r.status_code == 400
    assert scheduled == []


def test_briefs_and_cycles_are_refused_for_manual_audits(api, monkeypatch):
    client, _ = api

    async def forbidden(*a, **kw):
        raise AssertionError("must not generate a brief")

    monkeypatch.setattr(audits_router.audit_pipeline, "generate_content_brief", forbidden)
    state = audit_store.create_audit(
        "owner-id", TARGET, [], "execution analytics",
        crawl_summary=audit_pipeline.manual_import_summary("ChatGPT Pro", "execution analytics"),
    )
    cycle = client.post(f"/audits/{state.id}/cycle")
    assert cycle.status_code == 409

    audit_store.complete_audit(
        state.id, visibility_score=50.0, target_mention_rate=0.5, competitor_scores=[],
        prompts=[], recommendations=[{"id": "r1", "title": "t", "rationale": "r",
                                      "priority_score": 0.5, "brief": None}],
        crawl_summary=audit_pipeline.manual_import_summary("ChatGPT Pro", "execution analytics"),
    )
    brief = client.post(f"/audits/{state.id}/recommendations/r1/brief")
    assert brief.status_code == 409


def test_normal_audits_are_not_tagged_manual():
    state = audit_store.create_audit("u1", "acme.com", [], None)
    assert state.crawl_summary == {}
    assert not audit_pipeline.is_manual_import(state)
