# assistant.py (routes, RAG step R2)
# POST /api/assistant/ask -> the "Ask SnackTrack" assistant answers a question from the
# SnackTrack policy documents (RAG). No login needed: guests can ask too.
# (Step R3 adds the agent with database tools: dishes, allergens and "my order".)

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException

from app.assistant.knowledge_store import KnowledgeStore
from app.assistant.openai_models import AssistantNotConfiguredError, make_chat_model, make_embed
from app.assistant.rag_service import AssistantUnavailableError, QuestionError, RagService
from app.config import settings
from app.schemas.assistant import AskIn, AskOut

router = APIRouter(prefix="/api/assistant", tags=["Assistant"])


# Builds the RagService ONCE and then reuses it (lru_cache remembers the result), so the
# connection pool and the OpenAI clients are not re-created for every question.
# Without an OpenAI key this raises AssistantNotConfiguredError (and nothing is remembered).
@lru_cache
def build_rag_service() -> RagService:
    store = KnowledgeStore(settings.knowledge_db_url, make_embed(), settings.embedding_dimensions)
    return RagService(store, make_chat_model())


# FastAPI calls this for every request (Depends below); the tests replace it with a fake
def get_rag_service() -> RagService:
    try:
        return build_rag_service()
    except AssistantNotConfiguredError as error:
        raise HTTPException(status_code=503, detail=str(error))   # 503 = service unavailable


@router.post("/ask", response_model=AskOut)
def ask(body: AskIn, service: RagService = Depends(get_rag_service)):
    try:
        result = service.ask(body.question)
    except QuestionError as error:
        raise HTTPException(status_code=400, detail=str(error))   # 400 = bad request
    except AssistantUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error))
    return AskOut(answer=result.answer, sources=result.sources)
