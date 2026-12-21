# openai_models.py (RAG step R2)
# The ONLY file that talks to OpenAI. Everything else gets the models through these two
# functions, so the provider could be changed here without touching the rest.
#
#   make_embed()       -> a function: list of texts -> list of embeddings (1536 numbers each)
#   make_chat_model()  -> a LangChain chat model that writes the answers
#
# Rule 1: no OPENAI_API_KEY in .env -> AssistantNotConfiguredError (the route answers 503),
#         so the rest of SnackTrack keeps working without a key
# Rule 2: every call has a time limit and 2 automatic retries (OpenAI can be slow or busy)

from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.config import settings

TIMEOUT_SECONDS = 30


class AssistantNotConfiguredError(Exception):     # 503: no API key in .env
    pass


def check_key():
    if not settings.openai_api_key:                                         # Rule 1
        raise AssistantNotConfiguredError("The assistant is not set up yet (no OpenAI API key)")


def make_embed():
    check_key()
    embeddings = OpenAIEmbeddings(
        model=settings.openai_embedding_model,
        api_key=settings.openai_api_key,
        dimensions=settings.embedding_dimensions,   # must match the VECTOR(1536) column
        # Our chunks are short, so there is no need to count tokens first (that would also
        # download an extra tokenizer file on the first run)
        check_embedding_ctx_length=False,
        timeout=TIMEOUT_SECONDS, max_retries=2,                              # Rule 2
    )
    # embed_documents: list of texts in, list of embeddings out (ONE request for all of them)
    return embeddings.embed_documents


def make_chat_model():
    check_key()
    return ChatOpenAI(
        model=settings.openai_chat_model,
        api_key=settings.openai_api_key,
        timeout=TIMEOUT_SECONDS, max_retries=2,                              # Rule 2
    )
