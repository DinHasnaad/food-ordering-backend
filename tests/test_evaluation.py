# test_evaluation.py (RAG step R5)
# Tests the R5 additions WITHOUT OpenAI, LangSmith or Ragas (fakes only, no cost):
#   - agent.py Rule 9 (trace name/tags/metadata, no personal data) and Rule 10 (contexts)
#   - tracing.py Rules 1-2 (only on when switched on in .env)
#   - evaluation/run_ragas.py Rules 1-4 (refusals, NaN skipped, errors score 0, the 0.70 gate)
#     and Rule 6 (answer_relevancy only for questions with a full answer)

import asyncio
import os

from langchain_core.messages import AIMessage
from langsmith import utils as langsmith_utils

from app.assistant import tracing
from app.assistant.agent import AgentAnswer, trace_config
from app.assistant.rag_service import DONT_KNOW
from evaluation.run_ragas import (METRICS, PASS_MARK, REFUSAL, average, evaluate,
                                  failing_metrics, metrics_for, score_sample)
from tests.test_assistant_agent import asks_for, make_agent

TRACE_VARIABLES = ["LANGSMITH_TRACING", "LANGSMITH_API_KEY", "LANGSMITH_PROJECT", "LANGSMITH_ENDPOINT"]


# Agent Rule 10: the answer keeps the text the tools returned (what Ragas checks against)
def test_agent_keeps_tool_results_as_contexts():
    agent, _, _ = make_agent([asks_for("search_policies", {"question": "refund time"}),
                              AIMessage(content="Refunds take 5 to 10 working days.")])
    result = agent.ask("How long does a refund take?")
    assert len(result.contexts) == 1
    assert "5 to 10 working days" in result.contexts[0]


# Agent Rule 9: LangSmith gets a name, tags and True/False metadata, never the user id or location
def test_trace_config_has_no_personal_data():
    config = trace_config(user_id=42, latitude=51.54)
    assert config["run_name"] == "Ask SnackTrack agent"
    assert config["metadata"] == {"logged_in": True, "has_location": True}
    assert "42" not in str(config) and "51.54" not in str(config)
    assert trace_config(None, None)["metadata"] == {"logged_in": False, "has_location": False}


# Tracing Rule 1: off (nothing set) unless switched on AND there is a key
# Tracing Rule 2: the evaluation can use its own project name
def test_tracing_only_when_switched_on(monkeypatch):
    for name in TRACE_VARIABLES:
        monkeypatch.setenv(name, "")      # monkeypatch puts them back as they were afterwards
        del os.environ[name]
    monkeypatch.setattr(tracing.settings, "langsmith_tracing", False)
    monkeypatch.setattr(tracing.settings, "langsmith_api_key", "lsv2-test")
    # start from the default (US) LangSmith, whatever LANGSMITH_ENDPOINT .env has
    monkeypatch.setattr(tracing.settings, "langsmith_endpoint", "")
    assert tracing.turn_on_tracing() is False
    assert "LANGSMITH_TRACING" not in os.environ

    monkeypatch.setattr(tracing.settings, "langsmith_tracing", True)
    monkeypatch.setattr(tracing.settings, "langsmith_api_key", "")
    assert tracing.turn_on_tracing() is False                  # switched on but no key

    monkeypatch.setattr(tracing.settings, "langsmith_api_key", "lsv2-test")
    assert tracing.turn_on_tracing(project="snacktrack-evaluation") is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGSMITH_PROJECT"] == "snacktrack-evaluation"
    assert "LANGSMITH_ENDPOINT" not in os.environ                 # default (US) LangSmith
    monkeypatch.setattr(tracing.settings, "langsmith_endpoint", "https://eu.api.smith.langchain.com")
    tracing.turn_on_tracing()
    assert os.environ["LANGSMITH_ENDPOINT"] == "https://eu.api.smith.langchain.com"   # EU account
    langsmith_utils.get_env_var.cache_clear()   # so later tests don't see the cached "true"


# ---------- evaluation/run_ragas.py ----------

DATASET = [
    {"category": "answerable", "question": "Can I cancel?", "reference": "Within 2 minutes."},
    {"category": "answerable", "question": "Refund time?", "reference": "5 to 10 working days."},
    {"category": "not_in_document", "question": "Weather?", "reference": DONT_KNOW},
    {"category": "not_in_document", "question": "Loyalty scheme?", "reference": DONT_KNOW},
]


# A fake agent: answers from a dictionary; "Refund time?" raises an error
class FakeAgent:
    def __init__(self, answers):
        self.answers = answers

    def ask(self, question):
        if question == "Refund time?":
            raise ConnectionError("OpenAI is down")
        return AgentAnswer(answer=self.answers[question], contexts=["some policy text"],
                           tools_used=["search_policies"])


def run(answers, scores):
    # A fake scorer: every metric gets the same score (no Ragas, no judge)
    async def scorer(sample):
        return {name: scores for name in METRICS}
    return asyncio.run(evaluate(FakeAgent(answers), scorer, DATASET))


# Rule 1: "I don't know" questions are not scored by Ragas, only by refusal_accuracy
# Rule 3: a question that errors scores 0 (it is NOT skipped)
def test_refusals_and_errors():
    samples, summary = run({"Can I cancel?": "Yes, within 2 minutes.",
                            "Weather?": DONT_KNOW, "Loyalty scheme?": "Yes, 10% off!"}, 0.9)
    assert samples[2]["refusal"] and samples[2]["scores"] == {}     # not sent to Ragas
    assert samples[1]["error"] == "OpenAI is down"
    assert samples[1]["scores"] == {name: 0.0 for name in METRICS}  # Rule 3
    assert summary["faithfulness"]["average"] == (0.9 + 0.0) / 2
    assert summary[REFUSAL]["average"] == 0.5                       # 1 of 2 said "I don't know"


# Rule 2: None and NaN are left out of the average and counted
def test_average_skips_missing_scores():
    assert average([1.0, None, float("nan"), 0.5]) == (0.75, 2)
    value, skipped = average([None])
    assert value is None and skipped == 1


# Rule 4: every average must be at least 0.70
def test_gate():
    good = {name: {"average": 0.8, "skipped": 0, "questions": 5} for name in METRICS + [REFUSAL]}
    assert PASS_MARK == 0.70
    assert failing_metrics(good) == []
    good["context_recall"]["average"] = 0.69
    good[REFUSAL]["average"] = None                       # nothing could be worked out = fail
    assert failing_metrics(good) == ["context_recall", REFUSAL]
    assert failing_metrics({"x": {"average": 0.70}}) == []           # exactly 0.70 passes


# Tracing: LangSmith caches environment variables; after turn_on_tracing it must see them
def test_langsmith_sees_tracing_turned_on(monkeypatch):
    for name in TRACE_VARIABLES:
        monkeypatch.setenv(name, "")
        del os.environ[name]
    langsmith_utils.get_env_var.cache_clear()
    assert langsmith_utils.tracing_is_enabled() is False     # read (and cached) while off
    monkeypatch.setattr(tracing.settings, "langsmith_tracing", True)
    monkeypatch.setattr(tracing.settings, "langsmith_api_key", "lsv2-test")
    tracing.turn_on_tracing()
    assert langsmith_utils.tracing_is_enabled() is True
    for name in TRACE_VARIABLES:                             # switch it off again for other tests
        os.environ.pop(name, None)
    langsmith_utils.get_env_var.cache_clear()


# ---------- Rule 6: answer_relevancy only where a full answer exists ----------

# A fake Ragas metric: remembers that it was called and gives a fixed score
class FakeMetric:
    def __init__(self, value):
        self.value = value
        self.called = 0

    async def ascore(self, **inputs):
        self.called += 1
        return self             # has .value, like a Ragas MetricResult


def test_relevancy_not_scored_for_honest_hedges():
    metrics = {name: FakeMetric(0.9) for name in METRICS}
    hedge = {"category": "hallucination_prone", "question": "Exact service fee?",
             "answer": "It is a small percentage; the exact figure is not given.",
             "contexts": ["a small service fee"], "reference": "Not given."}
    scores = asyncio.run(score_sample(metrics, hedge))
    assert "answer_relevancy" not in scores                    # not asked, not scored
    assert metrics["answer_relevancy"].called == 0              # and no judge call paid for
    assert scores["faithfulness"] == 0.9                        # still checked for invented facts
    full = dict(hedge, category="answerable")
    assert "answer_relevancy" in asyncio.run(score_sample(metrics, full))
    assert metrics_for(full) == METRICS


def test_relevancy_average_uses_full_answer_questions_only():
    dataset = [
        {"category": "answerable", "question": "Can I cancel?", "reference": "Within 2 minutes."},
        {"category": "partial", "question": "Change address?", "reference": "Not stated."},
    ]

    async def scorer(sample):            # like score_sample: only the metrics that apply
        return {name: 0.8 for name in metrics_for(sample)}

    answers = {"Can I cancel?": "Yes, within 2 minutes.", "Change address?": "Not stated."}
    _, summary = asyncio.run(evaluate(FakeAgent(answers), scorer, dataset))
    assert summary["answer_relevancy"] == {"average": 0.8, "skipped": 0, "questions": 1}
    assert summary["faithfulness"]["questions"] == 2
