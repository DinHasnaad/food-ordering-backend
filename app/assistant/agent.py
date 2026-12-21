# agent.py (RAG step R3)
# The "Ask SnackTrack" AI AGENT, built with LangGraph.
#
# RAG (rag_service.py) always runs the same fixed path: search the documents -> answer.
# An AGENT is different: the chat model DECIDES which tools to call (and in what order)
# before it answers. Its 4 tools:
#   search_policies  the RAG search over the policy documents (refunds, delivery, allergies...)
#   find_dishes      dishes that can be ordered now, with allergen / diet / halal filters (database)
#   dish_facts       the exact allergens, diet and price of a dish by name (database)
#   my_order         the logged-in customer's order: status, minutes left, can cancel (database)
#
# LangGraph runs it as a small graph (a flowchart the code follows):
#
#   START -> [model] --asks for tools--> [tools] --> back to [model]
#                    --no tools-------> END (the model's reply is the answer)
#
# Rule 1: the question must be 3 to 500 characters (QuestionError -> 400)
# Rule 2: facts come ONLY from the tools (database + policy documents), never from the model's
#         memory; if the tools don't have it the agent says DONT_KNOW
# Rule 3: WHO is asking (user id) and WHERE they are (latitude/longitude) come from the request,
#         never from the model, so the model can't look at someone else's order
# Rule 4: at most MAX_ROUNDS rounds of tool calls; after that the model must answer with what
#         it has (it gets no tools), so the agent can never loop forever or run up the bill
# Rule 5: a tool that fails (e.g. an unknown allergen) sends the error back to the model as
#         text, so it can explain it or try again, instead of crashing the request
# Rule 6: any allergy answer ends with the cross contamination warning (once). Since R5 the
#         warning comes back inside the find_dishes / dish_facts results as "allergy_note"
# Rule 7: the answer comes back with its sources and the names of the tools used
# Rule 8: OpenAI or the knowledge database failing -> AssistantUnavailableError (503)
# Rule 9 (NEW, R5): every run is named "Ask SnackTrack agent" in LangSmith, with tags and
#         metadata (logged in or guest, location given or not). Never the user id or the
#         location itself, so the traces hold no personal data.
# Rule 10 (NEW, R5): the answer also keeps the text every tool returned (contexts), so the
#         Ragas evaluation can check the answer against what the agent actually read

import json
from dataclasses import dataclass, field
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages

from app.assistant.rag_service import (DONT_KNOW, MAX_QUESTION, MIN_QUESTION, TOP_K,
                                       AssistantUnavailableError, QuestionError)

MAX_ROUNDS = 3          # Rule 4
ALLERGY_WARNING = ("Kitchens may handle other allergens. If you have a severe allergy, "
                   "contact the restaurant before ordering.")
MENU_SOURCE = "SnackTrack menu (live)"
ORDER_SOURCE = "Your order (live)"

# The instructions for the model (Rules 2 and 6)
SYSTEM_PROMPT = f"""You are the SnackTrack assistant. SnackTrack is a London food delivery app for quick snacks.
Use the tools to find facts. Never answer from your own memory.
- Questions about rules and how SnackTrack works (refunds, cancelling, delivery, countdown, halal, allergies): use search_policies.
- If a question has several parts (for example "can I cancel AND how do I get my money back"), call search_policies once for EACH part.
- Questions about dishes, prices, what is open or what is free from an allergen: use find_dishes or dish_facts.
- Questions about the status of the customer's own order: use my_order.
- If the question is not about SnackTrack (for example the weather, news or travel), or the tools give nothing at all about it, reply with exactly this sentence and nothing else: {DONT_KNOW}
- If the tools answer only part of the question, START with the part you know, as a direct answer, then say in one short sentence which part the information does not cover. Do not use the sentence "{DONT_KNOW}" for a partial answer.
- Never invent dishes, prices, times, allergens or promises.
- If the question is about allergies, end with the allergy_note from the tool result, exactly once.
- Keep it short and friendly: 1 to 5 sentences, plain British English. Use £ for prices."""

# Rule 4: added when the tool rounds are used up
LAST_ROUND_NOTE = ("You cannot use any more tools. Answer now using only what the tools "
                   f"already returned, or reply with exactly: {DONT_KNOW}")


# What the graph remembers while it runs: the conversation so far and the tool rounds used.
# add_messages tells LangGraph to ADD new messages to the list instead of replacing it.
class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    rounds: int


# What /api/assistant/chat sends back
@dataclass
class AgentAnswer:
    answer: str
    sources: list[str] = field(default_factory=list)      # Rule 7
    tools_used: list[str] = field(default_factory=list)   # Rule 7
    contexts: list[str] = field(default_factory=list)     # NEW Rule 10: what the tools returned


# NEW Rule 9: the name, tags and metadata LangSmith shows for one run. LangGraph passes this
# "config" down to every model and tool call inside the run, so they are grouped under it.
# Without LangSmith switched on, it is simply ignored.
def trace_config(user_id, latitude) -> dict:
    return {
        "run_name": "Ask SnackTrack agent",
        "tags": ["snacktrack", "agent"],
        "metadata": {"logged_in": user_id is not None,       # True / False only (no user id)
                     "has_location": latitude is not None},  # True / False only (no address)
    }


class AgentService:
    # knowledge_store: the pgvector search (or a fake); chat_model: ChatOpenAI (or a fake);
    # assistant_tools: AssistantTools from tools.py (database facts)
    def __init__(self, knowledge_store, chat_model, assistant_tools):
        self.knowledge_store = knowledge_store
        self.chat_model = chat_model
        self.assistant_tools = assistant_tools

    # Builds the 4 tools for ONE question. They are made here (not once for the whole app)
    # because they need to know who is asking and where they are (Rule 3), and they write
    # into this question's sources and tools_used lists (Rule 7).
    def make_tools(self, answer: AgentAnswer, user_id, latitude, longitude):
        knowledge_store = self.knowledge_store
        assistant_tools = self.assistant_tools

        def note(tool_name, source):
            if tool_name not in answer.tools_used:
                answer.tools_used.append(tool_name)
            if source and source not in answer.sources:
                answer.sources.append(source)

        # The text under each tool (its docstring) is what the MODEL reads to decide when to
        # use it, so it is written for the model.
        @tool
        def search_policies(question: str) -> str:
            """Search the SnackTrack policy documents: refunds, cancelling, delivery area and
            fees, the countdown and order tracking, halal labels, allergy advice."""
            chunks = knowledge_store.search(question, k=TOP_K)
            for chunk in chunks:
                note("search_policies", f"{chunk.source} > {chunk.heading}")
            if not chunks:
                return "Nothing found."
            return "\n".join(f"[{n}] {chunk.text}" for n, chunk in enumerate(chunks, start=1))

        @tool
        def find_dishes(words: str = "", free_from: list[str] | None = None,
                        diet: str | None = None, halal: str | None = None) -> str:
            """Find dishes the customer can order right now from open restaurants that deliver
            to them, quickest first.
            words: what they want, e.g. "wrap" or "pizza" (empty = anything).
            free_from: allergens to avoid, e.g. ["nuts", "milk", "gluten"].
            diet: "vegetarian", "vegan" or "non_veg". halal: "halal"."""
            dishes = assistant_tools.find_dishes(words=words, free_from=free_from, diet=diet,
                                                 halal=halal, latitude=latitude,
                                                 longitude=longitude)       # Rule 3: location
            note("find_dishes", MENU_SOURCE)
            if not dishes:
                return "No dishes found."
            # NEW (R5): the allergy warning travels WITH the facts (Rule 6), so the answer's
            # warning is backed by what the tool returned (Ragas faithfulness)
            return json.dumps({"dishes": dishes, "allergy_note": ALLERGY_WARNING})

        @tool
        def dish_facts(dish_name: str) -> str:
            """Exact facts about a dish by name (in every restaurant): price, allergens,
            diet, halal label, prep minutes, and whether it is available."""
            facts = assistant_tools.dish_facts(dish_name)
            note("dish_facts", MENU_SOURCE)
            if not facts:
                return f"No dish called {dish_name}."
            return json.dumps({"dishes": facts, "allergy_note": ALLERGY_WARNING})   # NEW (R5)

        @tool
        def my_order(order_number: str | None = None) -> str:
            """The customer's own order: status, minutes left, whether it can be cancelled,
            and the items. No order number = their newest order."""
            note("my_order", None)
            if user_id is None:                                             # Rule 3
                return "The customer is not logged in. Ask them to log in to see their orders."
            order = assistant_tools.my_order(user_id, order_number)        # Rule 3: user id
            if order is None:
                return "No order found."
            note("my_order", ORDER_SOURCE)
            return json.dumps(order)

        return [search_policies, find_dishes, dish_facts, my_order]

    # Builds the LangGraph graph for one question (see the drawing at the top)
    def build_graph(self, tools):
        tools_by_name = {t.name: t for t in tools}
        model_with_tools = self.chat_model.bind_tools(tools)   # the model may ask for tools
        model_without_tools = self.chat_model                  # Rule 4: the last answer

        # Node 1: the model reads the conversation and either answers or asks for tools
        def call_model(state: AgentState):
            if state["rounds"] >= MAX_ROUNDS:                                   # Rule 4
                reply = model_without_tools.invoke(state["messages"]
                                                   + [SystemMessage(LAST_ROUND_NOTE)])
            else:
                reply = model_with_tools.invoke(state["messages"])
            return {"messages": [reply]}

        # Node 2: run every tool the model asked for and give it back the results
        def call_tools(state: AgentState):
            results = []
            for request in state["messages"][-1].tool_calls:
                try:
                    output = tools_by_name[request["name"]].invoke(request["args"])
                except Exception as error:                                     # Rule 5
                    output = f"Error: {error}"
                # tool_call_id links each result to the request it answers
                results.append(ToolMessage(content=str(output), tool_call_id=request["id"]))
            return {"messages": results, "rounds": state["rounds"] + 1}

        # The arrow out of the model: tools requested -> run them; otherwise finish
        def next_step(state: AgentState):
            return "tools" if state["messages"][-1].tool_calls else END

        graph = StateGraph(AgentState)
        graph.add_node("model", call_model)
        graph.add_node("tools", call_tools)
        graph.add_edge(START, "model")
        graph.add_conditional_edges("model", next_step, ["tools", END])
        graph.add_edge("tools", "model")
        return graph.compile()

    def ask(self, question: str, user_id: int | None = None,
            latitude: float | None = None, longitude: float | None = None) -> AgentAnswer:
        question = (question or "").strip()
        if not MIN_QUESTION <= len(question) <= MAX_QUESTION:                       # Rule 1
            raise QuestionError(f"Please ask a question of {MIN_QUESTION} to {MAX_QUESTION} characters")
        answer = AgentAnswer(answer="")
        try:
            graph = self.build_graph(self.make_tools(answer, user_id, latitude, longitude))
            final = graph.invoke({"messages": [SystemMessage(SYSTEM_PROMPT), HumanMessage(question)],
                                  "rounds": 0},
                                 config=trace_config(user_id, latitude))             # NEW Rule 9
            # NEW Rule 10: the text of every tool result (ToolMessage) the model read
            answer.contexts = [m.text for m in final["messages"] if isinstance(m, ToolMessage)]
            # .text = the reply as plain text (OpenAI can send it as a list of parts)
            answer.answer = final["messages"][-1].text.strip()
        except Exception as error:                                                  # Rule 8
            raise AssistantUnavailableError("The assistant is not available right now. "
                                            "Please try again in a minute.") from error
        if answer.answer == DONT_KNOW:            # Rule 7: a "don't know" has no sources
            answer.sources = []
        return answer
