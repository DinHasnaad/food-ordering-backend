# test_assistant_agent.py (RAG step R3)
# Tests the AgentService RULES (app/assistant/agent.py) and POST /api/assistant/chat with FAKES:
#   FakeStore      the policy search (from test_assistant_rag, no pgvector)
#   FakeTools      the database tools; they record what they were asked
#   FakeAgentModel a chat model that follows a SCRIPT: each reply is either "call these tools"
#                  or a final answer. No OpenAI, no key, no cost.

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, ToolMessage

import pytest

from app.assistant.agent import MAX_ROUNDS, AgentService
from app.assistant.rag_service import DONT_KNOW, AssistantUnavailableError, QuestionError
from app.main import app
from app.routers.assistant import get_agent_service
from app.services.restaurant_service import UnknownAllergenError
from tests.test_assistant_rag import FakeStore


# The model asks for one tool: name + arguments (like OpenAI's tool_calls)
def asks_for(name, args=None, call_id="call_1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args or {}, "id": call_id}])


class FakeAgentModel:
    def __init__(self, replies, fail=False):
        self.replies = list(replies)
        self.fail = fail
        self.calls = []          # (had tools?, messages it saw) for every call

    # The agent calls bind_tools once; the result is the model "with tools"
    def bind_tools(self, tools):
        self.tool_names = [t.name for t in tools]
        return WithTools(self)

    # Called directly = WITHOUT tools (the last round, Rule 4)
    def invoke(self, messages):
        return self.reply(messages, with_tools=False)

    def reply(self, messages, with_tools):
        if self.fail:
            raise ConnectionError("OpenAI is down")
        self.calls.append((with_tools, list(messages)))
        return self.replies.pop(0)


class WithTools:
    def __init__(self, model):
        self.model = model

    def invoke(self, messages):
        return self.model.reply(messages, with_tools=True)


class FakeTools:
    def __init__(self):
        self.asked = []

    def find_dishes(self, **kwargs):
        self.asked.append(("find_dishes", kwargs))
        if "chocolate" in (kwargs.get("free_from") or []):
            raise UnknownAllergenError("Unknown allergen: chocolate")
        return [{"dish": "Chicken wrap", "price": 6.5, "allergens": ["eggs"]}]

    def dish_facts(self, dish_name):
        self.asked.append(("dish_facts", dish_name))
        return [{"dish": "Chicken wrap", "allergens": ["eggs"]}]

    def my_order(self, user_id, order_number=None):
        self.asked.append(("my_order", user_id, order_number))
        return {"order_number": "ST-10042", "status": "preparing", "minutes_left": 12}


def make_agent(replies, store=None, fail=False):
    tools = FakeTools()
    model = FakeAgentModel(replies, fail=fail)
    return AgentService(store or FakeStore(), model, tools), model, tools


# The text the model got back from the tools in the last round
def tool_results(model):
    return [m.content for m in model.calls[-1][1] if isinstance(m, ToolMessage)]


# Rule 1: too short or too long questions are refused before the model is called
def test_question_length():
    agent, model, _ = make_agent([])
    with pytest.raises(QuestionError):
        agent.ask("hi")
    with pytest.raises(QuestionError):
        agent.ask("a" * 501)
    assert model.calls == []


# Rules 2 + 7: the model CHOOSES search_policies, gets the chunks, then answers with sources
def test_policy_question_uses_search_policies():
    agent, model, _ = make_agent([asks_for("search_policies", {"question": "refund time"}),
                                  AIMessage(content="Refunds take 5 to 10 working days.")])
    result = agent.ask("How long does a refund take?")
    assert result.answer == "Refunds take 5 to 10 working days."
    assert result.tools_used == ["search_policies"]
    assert result.sources == ["cancel-and-refunds.md > How refunds work"]
    assert "5 to 10 working days" in tool_results(model)[0]          # the chunk reached the model
    assert model.tool_names == ["search_policies", "find_dishes", "dish_facts", "my_order"]


# Rule 3: the LOCATION comes from the request, the allergen words from the model
def test_find_dishes_uses_request_location():
    agent, _, tools = make_agent([asks_for("find_dishes", {"words": "wrap", "free_from": ["nuts"]}),
                                  AIMessage(content="The Chicken wrap (£6.50) has no nuts.")])
    result = agent.ask("Any nut-free wraps near me?", latitude=51.54, longitude=-0.14)
    name, args = tools.asked[0]
    assert name == "find_dishes"
    assert args["free_from"] == ["nuts"] and args["words"] == "wrap"
    assert (args["latitude"], args["longitude"]) == (51.54, -0.14)
    assert result.sources == ["SnackTrack menu (live)"]
    # NEW (R5) Rule 6: the allergy warning comes back WITH the dishes
    assert "severe allergy" in result.contexts[0] and '"dishes"' in result.contexts[0]


# Rule 3: my_order uses the LOGGED-IN user's id; a guest gets "please log in", no database call
def test_my_order_needs_login():
    agent, _, tools = make_agent([asks_for("my_order"), AIMessage(content="12 minutes left.")])
    result = agent.ask("Where is my order?", user_id=7)
    assert tools.asked == [("my_order", 7, None)]
    assert result.sources == ["Your order (live)"]

    agent, model, tools = make_agent([asks_for("my_order"), AIMessage(content="Please log in.")])
    agent.ask("Where is my order?", user_id=None)
    assert tools.asked == []
    assert "not logged in" in tool_results(model)[0]


# Rule 4: a model that keeps asking for tools is stopped after MAX_ROUNDS rounds and must answer
def test_max_rounds_then_answer_without_tools():
    replies = [asks_for("dish_facts", {"dish_name": "wrap"}, f"call_{n}") for n in range(MAX_ROUNDS)]
    agent, model, tools = make_agent(replies + [AIMessage(content="The Chicken wrap contains eggs.")])
    result = agent.ask("What is in the chicken wrap?")
    assert result.answer == "The Chicken wrap contains eggs."
    assert len(tools.asked) == MAX_ROUNDS                      # 3 rounds of tools, no more
    assert [had_tools for had_tools, _ in model.calls] == [True, True, True, False]
    assert "cannot use any more tools" in model.calls[-1][1][-1].content


# Rule 5: a failing tool (unknown allergen) goes back to the model as text, no crash
def test_tool_error_goes_back_to_the_model():
    agent, model, _ = make_agent([asks_for("find_dishes", {"free_from": ["chocolate"]}),
                                  AIMessage(content="Chocolate is not one of the 14 allergens.")])
    result = agent.ask("Any chocolate-free dishes?")
    assert result.answer.startswith("Chocolate is not")
    assert tool_results(model) == ["Error: Unknown allergen: chocolate"]


# Rules 2, 6, 7: the instructions say "tools only", "don't know" and the allergy warning;
# a "don't know" answer has no sources
def test_instructions_and_dont_know():
    agent, model, _ = make_agent([asks_for("search_policies", {"question": "mars"}),
                                  AIMessage(content=DONT_KNOW)])
    result = agent.ask("Do you deliver to Mars?")
    assert result.answer == DONT_KNOW and result.sources == []
    instructions = model.calls[0][1][0].content
    assert "Never answer from your own memory" in instructions
    assert DONT_KNOW in instructions and "allergy_note" in instructions   # CHANGED (R5)
    assert "START with the part you know" in instructions                # NEW (R5): partial answers


# Rule 8: OpenAI (or the knowledge database) failing -> AssistantUnavailableError
def test_failure_becomes_unavailable():
    agent, _, _ = make_agent([], fail=True)
    with pytest.raises(AssistantUnavailableError):
        agent.ask("Can I cancel?")


# The route: 200 with answer, sources and tools used; 400 for a bad question; guests allowed
def test_chat_route():
    agent, _, tools = make_agent([asks_for("my_order"), AIMessage(content="Please log in first.")])
    app.dependency_overrides[get_agent_service] = lambda: agent
    try:
        client = TestClient(app)
        ok = client.post("/api/assistant/chat", json={"question": "Where is my order?"})
        assert ok.status_code == 200
        assert ok.json() == {"answer": "Please log in first.", "sources": [], "tools_used": ["my_order"]}
        assert tools.asked == []                                   # guest: no order looked up
        assert client.post("/api/assistant/chat", json={"question": "?"}).status_code == 400
    finally:
        app.dependency_overrides.clear()

# NEW (R4): a token that is sent but expired (or fake) gets 401, so the chat panel can
# refresh it and ask again; no token at all = guest (see test_chat_route above)
def test_chat_route_expired_token_gets_401():
    agent, _, tools = make_agent([AIMessage(content="Hello")])
    app.dependency_overrides[get_agent_service] = lambda: agent
    try:
        client = TestClient(app)
        response = client.post("/api/assistant/chat", json={"question": "Where is my order?"},
                               headers={"Authorization": "Bearer not-a-real-token"})
        assert response.status_code == 401
        assert tools.asked == []                                   # nothing was looked up
    finally:
        app.dependency_overrides.clear()
