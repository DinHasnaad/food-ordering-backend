# test_assistant_knowledge.py (RAG step R1)
# Part 1: the chunker RULES (no database, no AI).
# Part 2: the knowledge store against a REAL pgvector database, with a FAKE embedding
#         function instead of an AI model. Skipped when the knowledge database isn't
#         running (docker compose up -d), so the other tests still pass anywhere.

import hashlib
import math

import pytest
from sqlalchemy import create_engine, text

from app.assistant.chunker import Chunk, chunk_document, chunk_folder, split_long_text
from app.assistant.knowledge_store import KnowledgeStore
from app.config import settings

DOCUMENT = """# Cancelling an order and refunds

## Free cancel within 2 minutes
You can cancel within 2 minutes of paying.
The button shows a timer.

## Empty section

## How refunds work
Refunds go back to the card you paid with.
"""


# ---------- Part 1: the chunker ----------

# Rule 1 + Rule 4: one chunk per "## " section, the empty one is skipped
def test_one_chunk_per_section_and_empty_skipped():
    chunks = chunk_document(DOCUMENT, "cancel.md")
    assert [c.heading for c in chunks] == ["Free cancel within 2 minutes", "How refunds work"]
    assert all(c.source == "cancel.md" for c in chunks)


# Rule 3: each chunk starts with "Title > Heading:" and the lines are joined into one paragraph
def test_chunk_text_has_title_and_heading():
    first = chunk_document(DOCUMENT, "cancel.md")[0]
    assert first.text == ("Cancelling an order and refunds > Free cancel within 2 minutes: "
                          "You can cancel within 2 minutes of paying. The button shows a timer.")


# Rule 2: a long section is cut at sentence ends into parts of at most MAX_CHARS
def test_long_text_is_split_at_sentence_ends():
    text_ = " ".join(f"Sentence number {n} is here." for n in range(40))   # about 1,000 chars
    parts = split_long_text(text_, max_chars=200)
    assert len(parts) > 1
    assert all(len(p) <= 200 for p in parts)
    assert all(p.endswith(".") for p in parts)
    assert " ".join(parts) == text_            # nothing lost, nothing added


# The real knowledge/ folder: 5 documents, every chunk short enough, and the allergy
# warning about cross contamination is there (the assistant must be able to find it)
def test_real_knowledge_folder():
    chunks = chunk_folder()
    assert {c.source for c in chunks} == {"allergies.md", "cancel-and-refunds.md",
                                          "countdown-and-tracking.md", "delivery.md", "halal.md"}
    assert all(len(c.text) <= 600 for c in chunks)      # 500 + the "Title > Heading:" start
    assert any(c.heading == "Cross contamination" for c in chunks)


# ---------- Part 2: the knowledge store with real pgvector ----------

DIMENSIONS = 64


# A FAKE embedding: each word adds 1 to one of 64 positions (chosen by a hash of the word),
# then the list is scaled to length 1. Texts that share words get close vectors.
# Good enough to test the database part; the real meaning-based embeddings come in step R2.
def fake_embed(texts: list[str]) -> list[list[float]]:
    vectors = []
    for t in texts:
        vector = [0.0] * DIMENSIONS
        for word in t.lower().replace(".", " ").replace(":", " ").replace("?", " ").split():
            position = int(hashlib.md5(word.encode()).hexdigest(), 16) % DIMENSIONS
            vector[position] += 1.0
        length = math.sqrt(sum(n * n for n in vector)) or 1.0
        vectors.append([n / length for n in vector])
    return vectors


# Connects to the knowledge database, or skips the test if it isn't running.
# Uses its own table "knowledge_chunks_test" (dropped before and after), so the real
# knowledge_chunks table is never touched.
@pytest.fixture
def store():
    try:
        with create_engine(settings.knowledge_db_url).connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception:
        pytest.skip("knowledge database (pgvector) is not running")
    store = KnowledgeStore(settings.knowledge_db_url, fake_embed, DIMENSIONS,
                           table="knowledge_chunks_test")
    drop = text("DROP TABLE IF EXISTS knowledge_chunks_test")
    with store.engine.begin() as connection:
        connection.execute(drop)
    yield store                                   # the test runs here
    with store.engine.begin() as connection:
        connection.execute(drop)
    store.engine.dispose()                        # close the connections


# Rules 1-3: create, save, and the closest chunk comes back first
def test_store_saves_and_finds_closest(store):
    store.create_table()
    chunks = [
        Chunk("cancel.md", "How refunds work", "Refunds go back to the card you paid with."),
        Chunk("allergies.md", "Cross contamination", "Kitchens may also handle nuts and sesame."),
        Chunk("delivery.md", "Delivery fee", "Each restaurant sets its own delivery fee."),
    ]
    saved = store.replace_all(chunks)
    assert saved == 3 and store.count() == 3
    results = store.search("Do kitchens handle nuts?", k=2)
    assert results[0].heading == "Cross contamination"
    assert results[0].distance <= results[1].distance       # closest first


# Rule 2: running it again replaces the chunks instead of adding duplicates
def test_replace_all_never_duplicates(store):
    store.create_table()
    chunk = [Chunk("a.md", "A", "Some text about refunds.")]
    store.replace_all(chunk)
    store.replace_all(chunk)
    assert store.count() == 1
