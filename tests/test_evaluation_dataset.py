# test_evaluation_dataset.py (RAG step R1)
# Checks the evaluation dataset is well formed, so Ragas (step R5) never fails on a typo.

from evaluation.dataset import EVALUATION_DATASET

CATEGORIES = {"answerable", "not_in_document", "hallucination_prone", "partial",
              "multi_section", "live_data", "allergy_safety"}


# Every entry has exactly category, question and reference, all filled in
def test_every_entry_is_complete():
    for entry in EVALUATION_DATASET:
        assert set(entry) == {"category", "question", "reference"}
        assert entry["question"].strip() and entry["reference"].strip()


# Only known categories, and every category is used at least twice
def test_categories():
    used = [entry["category"] for entry in EVALUATION_DATASET]
    assert set(used) == CATEGORIES
    assert all(used.count(category) >= 2 for category in CATEGORIES)


# No question is asked twice
def test_no_duplicate_questions():
    questions = [entry["question"].lower() for entry in EVALUATION_DATASET]
    assert len(questions) == len(set(questions))
