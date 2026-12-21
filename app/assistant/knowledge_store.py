# knowledge_store.py (RAG step R1)
# Saves the document chunks and their EMBEDDINGS in a vector database, and finds the
# chunks closest to a question. This is the "R" (retrieval) of RAG.
#
# An embedding is a list of numbers (e.g. 1024 of them) that stands for the MEANING of a text.
# Texts with similar meaning get similar numbers, so "Can I get my money back?" lands close to
# the chunk "How refunds work", even though the words are different.
#
# The vector database is PostgreSQL with the pgvector extension, in its OWN Docker container
# (knowledge-db in docker-compose.yml, port 5433). It is separate from the main food_ordering
# database: the knowledge can be rebuilt at any time from the knowledge/ folder.
#
# The embedding model is passed in as a function ("embed"), so:
#   - this file does not care which AI provider makes the embeddings (step R2 adds the real one)
#   - the tests can pass a simple fake function and need no AI provider at all
#
# Rule 1: create_table is safe to run again (IF NOT EXISTS)
# Rule 2: replace_all deletes the old chunks first, so running the ingest again never
#         leaves duplicates (the documents are the single source of truth)
# Rule 3: search returns the k closest chunks, closest first, using cosine distance (<=>):
#         0 = same meaning, 2 = opposite meaning

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy import create_engine, text

from app.assistant.chunker import Chunk

# A function that turns a list of texts into a list of embeddings (one list of numbers per text)
EmbedFunction = Callable[[list[str]], list[list[float]]]


# One search result: a chunk and how far it is from the question
@dataclass
class FoundChunk:
    source: str
    heading: str
    text: str
    distance: float   # smaller = closer in meaning


# pgvector reads a vector written as text, e.g. "[0.12,-0.5,0.33]"
def to_vector_text(numbers: list[float]) -> str:
    return "[" + ",".join(f"{n:.6f}" for n in numbers) + "]"


class KnowledgeStore:
    # table: the tests pass "knowledge_chunks_test", so they never touch the real chunks
    def __init__(self, database_url: str, embed: EmbedFunction, dimensions: int,
                 table: str = "knowledge_chunks"):
        # Its own connection pool to the knowledge database (not the main SessionLocal)
        self.engine = create_engine(database_url)
        self.embed = embed
        self.dimensions = dimensions   # must match the embedding model (e.g. 1024)
        self.table = table             # a fixed name from our code, never from a user

    # Rule 1: switch pgvector on and make the table, if they don't exist yet
    def create_table(self):
        with self.engine.begin() as connection:   # begin() = commit at the end of the block
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            connection.execute(text(
                f"CREATE TABLE IF NOT EXISTS {self.table} ("
                " id SERIAL PRIMARY KEY,"
                " source VARCHAR(100) NOT NULL,"
                " heading VARCHAR(200) NOT NULL,"
                " content TEXT NOT NULL,"
                f" embedding VECTOR({self.dimensions}) NOT NULL)"
            ))

    # Rule 2: throw away the old chunks and save the new ones with their embeddings.
    # One transaction: if anything fails, the old chunks stay (no half-empty knowledge).
    def replace_all(self, chunks: list[Chunk]) -> int:
        vectors = self.embed([chunk.text for chunk in chunks])   # ONE call for all chunks
        with self.engine.begin() as connection:
            connection.execute(text(f"DELETE FROM {self.table}"))
            for chunk, vector in zip(chunks, vectors):          # zip = walk both lists together
                connection.execute(
                    text(f"INSERT INTO {self.table} (source, heading, content, embedding) "
                         "VALUES (:source, :heading, :content, CAST(:embedding AS vector))"),
                    {"source": chunk.source, "heading": chunk.heading,
                     "content": chunk.text, "embedding": to_vector_text(vector)},
                )
        return len(chunks)

    # Rule 3: embed the question, then let pgvector sort every chunk by distance to it
    def search(self, question: str, k: int = 3) -> list[FoundChunk]:
        question_vector = to_vector_text(self.embed([question])[0])
        with self.engine.connect() as connection:
            rows = connection.execute(
                text("SELECT source, heading, content, "
                     "embedding <=> CAST(:question AS vector) AS distance "
                     f"FROM {self.table} ORDER BY distance LIMIT :k"),
                {"question": question_vector, "k": k},
            ).all()
        return [FoundChunk(source=row.source, heading=row.heading, text=row.content,
                           distance=float(row.distance)) for row in rows]

    # How many chunks are saved (used by the ingest script to report what it did)
    def count(self) -> int:
        with self.engine.connect() as connection:
            return connection.execute(text(f"SELECT COUNT(*) FROM {self.table}")).scalar_one()
