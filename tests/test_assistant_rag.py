# test_assistant_rag.py (RAG step R2)
# Tests the RagService RULES and the /api/assistant/ask route with FAKES:
# a fake knowledge store (no pgvector) and a fake chat model (no OpenAI, no key, no cost).
# The fake model records the prompt it was given, so the tests can check what the REAL
# model would see.

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

import pytest

from app.assistant.knowledge_store import FoundChunk
from app.assistant.rag_service import DONT_KNOW, AssistantUnavailableError, QuestionError, RagService
from app.main import app
from app.routers.assistant import get_rag_service

REFUND_CHUNK = FoundChunk("cancel-and-refunds.md", "How refunds work",
                          "Cancelling an order and refunds > How refunds work: Refunds go back to "
                          "the card you paid with in 5 to 10 working days.", 0.21)
CANCEL_CHUNK = FoundChunk("cancel-and-refunds.md", "How refunds work",
                          "Cancelling an order and refunds > How refunds work: Asking twice never "
                          "refunds twice.", 0.30)


class FakeStore:
    def __init__(self, chunks=None, fail=False):
        self.chunks = chunks if chunks is not None else [REFUND_CHUNK, CANCEL_CHUNK]
        self.fail = fail
        self.asked = []

    def search(self, question, k=3):
        if self.fail:
            raise ConnectionError("knowledge database is down")
        self.asked.append((question, k))
        return self.chunks


# A fake chat model: a LangChain Runnable that saves the prompt and returns a fixed reply
def fake_model(reply):
    seen = []

    def answer(prompt_value):
        seen.append(prompt_value.to_messages())    # [SystemMessage, HumanMessage]
        return AIMessage(content=reply)
    model = RunnableLambda(answer)
    model.seen = seen
    return model


# Rule 1: too short or too long questions are refused before anything is searched
def test_question_length():
    store = FakeStore()
    service = RagService(store, fake_model("x"))
    with pytest.raises(QuestionError):
        service.ask("  hi ")
    with pytest.raises(QuestionError):
        service.ask("a" * 501)
    assert store.asked == []


# Rules 2, 3, 6: the closest chunks go into the prompt; the answer comes back with its source once
def test_answer_uses_retrieved_chunks_and_lists_sources():
    model = fake_model("Refunds go back to your card in 5 to 10 working days.")
    result = RagService(FakeStore(), model).ask("How long does a refund take?")
    assert result.answer.startswith("Refunds go back")
    assert result.sources == ["cancel-and-refunds.md > How refunds work"]   # same heading only once
    system, human = model.seen[0]
    assert "[1] Cancelling an order and refunds > How refunds work" in system.content
    assert "ONLY the facts in the context" in system.content
    assert human.content == "How long does a refund take?"


# Rule 3: the "don't know" sentence is in the instructions, and a don't-know answer has no sources
def test_dont_know_has_no_sources():
    model = fake_model(DONT_KNOW)
    result = RagService(FakeStore(), model).ask("What is the weather like?")
    assert result.answer == DONT_KNOW and result.sources == []
    assert DONT_KNOW in model.seen[0][0].content


# Rule 5: the allergy warning is part of the instructions
def test_allergy_warning_in_instructions():
    model = fake_model("ok")
    RagService(FakeStore(), model).ask("Is there gluten in the wraps?")
    assert "severe allergy" in model.seen[0][0].content


# Rule 7: the knowledge database (or OpenAI) failing -> AssistantUnavailableError, not a crash
def test_failure_becomes_unavailable():
    with pytest.raises(AssistantUnavailableError):
        RagService(FakeStore(fail=True), fake_model("x")).ask("Can I cancel?")


# The route: 200 with answer + sources, 400 for a bad question, 503 when unavailable
def test_route():
    app.dependency_overrides[get_rag_service] = lambda: RagService(FakeStore(), fake_model("Yes."))
    try:
        client = TestClient(app)
        ok = client.post("/api/assistant/ask", json={"question": "Can I cancel?"})
        assert ok.status_code == 200
        assert ok.json() == {"answer": "Yes.", "sources": ["cancel-and-refunds.md > How refunds work"]}
        assert client.post("/api/assistant/ask", json={"question": "?"}).status_code == 400
        app.dependency_overrides[get_rag_service] = lambda: RagService(FakeStore(fail=True), fake_model("x"))
        assert client.post("/api/assistant/ask", json={"question": "Can I cancel?"}).status_code == 503
    finally:
        app.dependency_overrides.clear()


# No OPENAI_API_KEY -> 503 with a clear message (the rest of SnackTrack keeps working)
def test_route_without_key(monkeypatch):
    from app.config import settings
    from app.routers.assistant import build_rag_service
    monkeypatch.setattr(settings, "openai_api_key", "")
    build_rag_service.cache_clear()
    response = TestClient(app).post("/api/assistant/ask", json={"question": "Can I cancel?"})
    assert response.status_code == 503
    assert "OpenAI API key" in response.json()["detail"]
