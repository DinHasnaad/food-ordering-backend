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
