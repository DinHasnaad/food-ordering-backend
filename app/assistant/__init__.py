# The "Ask SnackTrack" assistant (RAG + agent):
#   chunker.py          splits the policy documents in knowledge/ into small pieces
#   knowledge_store.py  saves those pieces with their embeddings in pgvector, and finds the closest ones
#   tools.py            facts the agent can look up in the SnackTrack database (dishes, allergens, my order)
