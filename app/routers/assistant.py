# assistant.py (routes, RAG step R2)
# POST /api/assistant/ask -> the "Ask SnackTrack" assistant answers a question from the
# SnackTrack policy documents (RAG). No login needed: guests can ask too.
# NEW (step R3): POST /api/assistant/chat -> the AI AGENT, which can also use the database
# (dishes, allergens, "my order"). Guests can use it too; "my order" needs a login.

from functools import lru_cache

from fastapi import APIRouter, Depends, HTTPException

from app.assistant.agent import AgentService            # NEW (R3)
from app.assistant.knowledge_store import KnowledgeStore
from app.assistant.tools import AssistantTools          # NEW (R3)
from app.assistant.openai_models import AssistantNotConfiguredError, make_chat_model, make_embed
from app.assistant.rag_service import AssistantUnavailableError, QuestionError, RagService
from app.config import settings
from app.dependencies import get_optional_user          # NEW (R3)
from app.routers.orders import get_checkout_service     # NEW (R3)
from app.routers.restaurants import get_restaurant_service   # NEW (R3)
from app.schemas.assistant import AskIn, AskOut
from app.schemas.assistant import ChatIn, ChatOut       # NEW (R3)
from app.metrics import ASSISTANT_QUESTIONS             # NEW (#105)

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
    ASSISTANT_QUESTIONS.labels("ask").inc()      # NEW (#105): count every question
    try:
        result = service.ask(body.question)
    except QuestionError as error:
        raise HTTPException(status_code=400, detail=str(error))   # 400 = bad request
    except AssistantUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error))
    return AskOut(answer=result.answer, sources=result.sources)


# NEW (R3): builds the agent for each request. The knowledge store and the chat model are the
# SAME ones the RAG service uses (made once, see build_rag_service); the database services
# are new for every request because they use this request's database session.
def get_agent_service(restaurant_service=Depends(get_restaurant_service),
                      checkout_service=Depends(get_checkout_service)) -> AgentService:
    rag_service = get_rag_service()          # 503 if there is no OpenAI key
    return AgentService(rag_service.knowledge_store, rag_service.chat_model,
                        AssistantTools(restaurant_service, checkout_service))


# NEW (R3): POST /api/assistant/chat -> the agent decides which tools to use, then answers
@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, user: dict | None = Depends(get_optional_user),
         service: AgentService = Depends(get_agent_service)):
    ASSISTANT_QUESTIONS.labels("chat").inc()     # NEW (#105): count every question
    try:
        result = service.ask(body.question, user_id=user["id"] if user else None,
                             latitude=body.latitude, longitude=body.longitude)
    except QuestionError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except AssistantUnavailableError as error:
        raise HTTPException(status_code=503, detail=str(error))
    return ChatOut(answer=result.answer, sources=result.sources, tools_used=result.tools_used)
