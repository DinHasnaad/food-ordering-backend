# assistant.py (schemas, RAG step R2)
# What POST /api/assistant/ask receives and sends back.

from pydantic import BaseModel


# Sent by the chat box, e.g. {"question": "Can I cancel my order?"}
class AskIn(BaseModel):
    question: str


# Sent back, e.g. {"answer": "Yes, within 2 minutes...", "sources": ["cancel-and-refunds.md > ..."]}
class AskOut(BaseModel):
    answer: str
    sources: list[str]


# NEW (RAG step R3): what POST /api/assistant/chat (the agent) receives, e.g.
# {"question": "Any nut-free wraps near me?", "latitude": 51.54, "longitude": -0.14}
# The location is optional: without it, restaurants are not filtered by distance.
class ChatIn(BaseModel):
    question: str
    latitude: float | None = None
    longitude: float | None = None


# NEW (RAG step R3): the agent's answer, its sources and the tools it decided to use
class ChatOut(BaseModel):
    answer: str
    sources: list[str]
    tools_used: list[str]
