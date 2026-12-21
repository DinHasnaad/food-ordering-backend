# run_ragas.py (RAG step R5)
# EVALUATES the "Ask SnackTrack" agent with RAGAS and fails if it is not good enough.
# Run it from the backend folder (needs Docker knowledge-db, PostgreSQL and the OpenAI key):
#     python -m evaluation.run_ragas
#
# What it does:
#   1. asks the REAL agent every question in evaluation/dataset.py (21 questions)
#   2. Ragas uses an OpenAI model as a JUDGE to score each answer from 0 to 1:
#        faithfulness       is every claim in the answer backed by what the tools returned?
#                           (low = the agent made something up: a hallucination)
#        answer_relevancy   does the answer actually address the question?
#        context_precision  was what the tools returned useful for the expected answer?
#        context_recall     did the tools find everything the expected answer needs?
#   3. prints a table (one row per question), saves evaluation/results.json
#   4. exits with code 1 if any average is below PASS_MARK, so a CI pipeline stage fails
#
# Rule 1: questions whose expected answer is "I don't know" (not_in_document) are NOT scored
#         with the 4 Ragas metrics (there is nothing to be faithful to). They are checked by
#         refusal_accuracy instead: did the agent say exactly "I don't know..."?
# Rule 2: a score Ragas cannot work out (NaN = "not a number") is left out of the average
#         and counted, instead of turning the whole average into NaN
# Rule 3: a question the agent fails on (an error) scores 0 for everything, so errors
#         can never make the result look better
# Rule 4: the gate: EVERY average (the 4 metrics + refusal_accuracy) must be >= PASS_MARK (0.70)
# Rule 5: the evaluation's traces go to their own LangSmith project "snacktrack-evaluation",
#         apart from real customer questions
# Rule 6 (decided 21 Dec): answer_relevancy is scored ONLY for questions that have a full
#         answer (FULL_ANSWER_CATEGORIES). Ragas sets answer_relevancy to 0 for any
#         "noncommittal" answer, so an HONEST "the guide doesn't give the exact fee" would
#         always score 0, although that is exactly what we want the agent to say. Those
#         questions (hallucination_prone, partial, not_in_document) are still checked by
#         faithfulness (no invented facts) and context recall.

import asyncio
import json
import math
import sys
from pathlib import Path

from app.assistant.rag_service import DONT_KNOW
from evaluation.dataset import EVALUATION_DATASET

PASS_MARK = 0.70                                                    # Rule 4 (Pawan's gate)
METRICS = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
REFUSAL = "refusal_accuracy"
# Rule 6: the categories whose reference is a full answer (see evaluation/dataset.py)
FULL_ANSWER_CATEGORIES = {"answerable", "multi_section", "live_data", "allergy_safety"}
RESULTS_FILE = Path(__file__).parent / "results.json"
NO_CONTEXT = "(the tools returned nothing)"     # Ragas needs at least one context text


# Rule 1: is the expected answer "I don't know"?
def is_refusal_question(item: dict) -> bool:
    return item["reference"] == DONT_KNOW


# Step 1: ask the agent every question. agent = AgentService (or a fake in the tests).
def collect_samples(agent, dataset=EVALUATION_DATASET) -> list[dict]:
    samples = []
    for item in dataset:
        sample = {"category": item["category"], "question": item["question"],
                  "reference": item["reference"], "answer": "", "contexts": [],
                  "tools_used": [], "error": None}
        try:
            result = agent.ask(item["question"])
            sample["answer"] = result.answer
            sample["contexts"] = result.contexts
            sample["tools_used"] = result.tools_used
        except Exception as error:                                   # Rule 3
            sample["error"] = str(error)
        samples.append(sample)
    return samples


# Rule 6: which metrics apply to this sample
def metrics_for(sample: dict) -> list[str]:
    if sample["category"] in FULL_ANSWER_CATEGORIES:
        return METRICS
    return [name for name in METRICS if name != "answer_relevancy"]


# Step 2: the Ragas metrics for ONE sample. metrics = {name: Ragas metric object}.
# Each metric needs different inputs, so each one gets only what it asks for.
async def score_sample(metrics: dict, sample: dict) -> dict:
    question, answer = sample["question"], sample["answer"]
    contexts = sample["contexts"] or [NO_CONTEXT]
    reference = sample["reference"]
    calls = {
        "faithfulness": lambda: metrics["faithfulness"].ascore(
            user_input=question, response=answer, retrieved_contexts=contexts),
        "answer_relevancy": lambda: metrics["answer_relevancy"].ascore(
            user_input=question, response=answer),
        "context_precision": lambda: metrics["context_precision"].ascore(
            user_input=question, reference=reference, retrieved_contexts=contexts),
        "context_recall": lambda: metrics["context_recall"].ascore(
            user_input=question, retrieved_contexts=contexts, reference=reference),
    }
    names = metrics_for(sample)                                         # Rule 6
    # asyncio.gather = ask the judge about all the metrics AT THE SAME TIME (faster)
    results = await asyncio.gather(*(calls[name]() for name in names),
                                   return_exceptions=True)  # one failure must not stop the others
    scores = {}
    for name, result in zip(names, results):
        if isinstance(result, Exception):
            scores[name] = None               # Rule 2: could not be worked out
        else:
            scores[name] = result.value
    return scores


# Rule 2: average that skips None and NaN; returns (average, how many were skipped)
def average(values: list) -> tuple[float | None, int]:
    good = [v for v in values if v is not None and not math.isnan(v)]
    skipped = len(values) - len(good)
    return (sum(good) / len(good) if good else None), skipped


# Step 3: the averages for every metric + refusal_accuracy (Rule 1)
def summarise(samples: list[dict]) -> dict:
    summary = {}
    scored = [s for s in samples if not s["refusal"]]
    for name in METRICS:
        # Rule 6: only the samples this metric applies to
        applies = [s for s in scored if name in metrics_for(s)]
        value, skipped = average([s["scores"].get(name) for s in applies])
        summary[name] = {"average": value, "skipped": skipped, "questions": len(applies)}
    refusals = [s for s in samples if s["refusal"]]
    correct = [s for s in refusals if s["error"] is None and DONT_KNOW in s["answer"]]
    summary[REFUSAL] = {"average": len(correct) / len(refusals) if refusals else None,
                        "skipped": 0, "questions": len(refusals)}
    return summary


# Rule 4: the names of the averages below the pass mark (empty list = passed)
def failing_metrics(summary: dict, pass_mark: float = PASS_MARK) -> list[str]:
    return [name for name, result in summary.items()
            if result["average"] is None or result["average"] < pass_mark]


# Steps 1 to 3 together. scorer = the async function that scores one sample
# (score_sample with real Ragas metrics, or a fake in the tests).
async def evaluate(agent, scorer, dataset=EVALUATION_DATASET) -> tuple[list[dict], dict]:
    samples = collect_samples(agent, dataset)
    for sample, item in zip(samples, dataset):
        sample["refusal"] = is_refusal_question(item)                # Rule 1
        if sample["refusal"]:
            sample["scores"] = {}                           # Rule 1: refusal_accuracy only
        elif sample["error"] is not None:
            sample["scores"] = {name: 0.0 for name in metrics_for(sample)}   # Rule 3: 0
        else:
            sample["scores"] = await scorer(sample)
    return samples, summarise(samples)


# The real Ragas metrics, judged by OpenAI. ragas is imported HERE (not at the top), so the
# tests and the app never need it installed (it is only in requirements-eval.txt).
def make_ragas_metrics() -> dict:
    import os
    # Ragas sends usage statistics to its makers unless this is set: switch that off
    os.environ["RAGAS_DO_NOT_TRACK"] = "true"
    from openai import AsyncOpenAI
    from ragas.embeddings import OpenAIEmbeddings
    from ragas.llms import llm_factory
    from ragas.metrics.collections import (AnswerRelevancy, ContextPrecision, ContextRecall,
                                           Faithfulness)

    from app.config import settings

    client = AsyncOpenAI(api_key=settings.openai_api_key)
    # max_tokens 4096: the judge writes its reasons as JSON, which can be long
    judge = llm_factory(settings.openai_chat_model, client=client, max_tokens=4096)
    embeddings = OpenAIEmbeddings(client=client, model=settings.openai_embedding_model)
    return {
        "faithfulness": Faithfulness(llm=judge),
        "answer_relevancy": AnswerRelevancy(llm=judge, embeddings=embeddings),
        "context_precision": ContextPrecision(llm=judge),
        "context_recall": ContextRecall(llm=judge),
    }


# The real agent, built the same way as POST /api/assistant/chat builds it (as a guest)
def make_real_agent(db):
    from app.assistant.agent import AgentService
    from app.assistant.tools import AssistantTools
    from app.routers.assistant import get_rag_service
    from app.routers.orders import get_checkout_service
    from app.routers.restaurants import get_restaurant_service

    rag_service = get_rag_service()
    tools = AssistantTools(get_restaurant_service(db), get_checkout_service(db))
    return AgentService(rag_service.knowledge_store, rag_service.chat_model, tools)


def show(value, applies=True) -> str:
    if not applies:
        return " n/a"                         # Rule 6: not scored for this question
    return "  -  " if value is None or math.isnan(value) else f"{value:.2f}"


def print_report(samples: list[dict], summary: dict):
    print(f"\n{'#':>2}  {'category':<20}{'faith':>6}{'relev':>6}{'prec':>6}{'recall':>7}  question")
    for n, s in enumerate(samples, start=1):
        if s["refusal"]:
            row = "said I don't know" if DONT_KNOW in s["answer"] else "SHOULD SAY I DON'T KNOW"
            print(f"{n:>2}  {s['category']:<20}{row:>25}  {s['question']}")
        else:
            sc = s["scores"]
            relevancy = show(sc.get("answer_relevancy"), "answer_relevancy" in metrics_for(s))
            print(f"{n:>2}  {s['category']:<20}{show(sc.get('faithfulness')):>6}"
                  f"{relevancy:>6}{show(sc.get('context_precision')):>6}"
                  f"{show(sc.get('context_recall')):>7}  {s['question']}")
        if s["error"]:
            print(f"    ERROR: {s['error']}")
    print(f"\nAverages (pass mark {PASS_MARK}):")
    for name, result in summary.items():
        mark = "PASS" if name not in failing_metrics({name: result}) else "FAIL"
        skipped = f", {result['skipped']} skipped" if result["skipped"] else ""
        print(f"  {name:<18} {show(result['average'])}  {mark}  "
              f"({result['questions']} questions{skipped})")


def main() -> int:
    from app.assistant.tracing import turn_on_tracing
    from app.database import SessionLocal

    turn_on_tracing(project="snacktrack-evaluation")                  # Rule 5
    db = SessionLocal()
    try:
        agent = make_real_agent(db)
        metrics = make_ragas_metrics()
        samples, summary = asyncio.run(
            evaluate(agent, lambda sample: score_sample(metrics, sample)))
    finally:
        db.close()

    print_report(samples, summary)
    RESULTS_FILE.write_text(json.dumps({"summary": summary, "samples": samples}, indent=2),
                            encoding="utf-8")
    print(f"\nSaved {RESULTS_FILE.name}")
    failing = failing_metrics(summary)
    if failing:
        print(f"FAILED: below {PASS_MARK}: {', '.join(failing)}")
        return 1                     # exit code 1 = the CI stage fails
    print("PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
