# ingest.py (RAG step R2)
# Loads the knowledge into the vector database: reads every document in knowledge/,
# splits it into chunks, asks OpenAI for their embeddings, and saves them in pgvector.
#
# Run it once now, and again whenever a document in knowledge/ changes
# (it replaces the old chunks, so running it twice is safe):
#     python -m app.assistant.ingest
#
# Needs: docker compose up -d (knowledge-db running) and OPENAI_API_KEY in .env.
# Cost: a few thousand tokens of embeddings, a tiny fraction of a penny.

from app.assistant.chunker import chunk_folder
from app.assistant.knowledge_store import KnowledgeStore
from app.assistant.openai_models import make_embed
from app.config import settings


def main():
    chunks = chunk_folder()
    print(f"Read {len(chunks)} chunks from the knowledge folder")
    store = KnowledgeStore(settings.knowledge_db_url, make_embed(), settings.embedding_dimensions)
    store.create_table()
    saved = store.replace_all(chunks)
    print(f"Saved {saved} chunks with their embeddings in the knowledge database")
    for found in store.search("Can I get my money back?", k=1):   # a quick check that search works
        print(f'Test search "Can I get my money back?" -> {found.source} > {found.heading} '
              f"(distance {found.distance:.2f})")


# Runs only when started with "python -m app.assistant.ingest", not when imported
if __name__ == "__main__":
    main()
