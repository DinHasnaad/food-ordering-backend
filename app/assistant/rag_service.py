# rag_service.py (RAG step R2)
# Answers a customer's question from the SnackTrack policy documents (RAG):
#   R = Retrieval   find the chunks closest in meaning to the question (pgvector)
#   A = Augmented   put those chunks into the prompt, next to the question
#   G = Generation  the chat model writes the answer from them
#
# Rule 1: the question must be 3 to 500 characters (QuestionError -> 400)
# Rule 2: retrieve the TOP_K closest chunks
# Rule 3: the model is told to answer ONLY from those chunks; if they don't contain the answer
#         it must reply with exactly DONT_KNOW (no guessing, no general knowledge)
# Rule 4: if the chunks answer only PART of the question, say what is known and what isn't
# Rule 5: any allergy answer ends with the cross contamination warning
# Rule 6: the answer comes back with its sources (document > heading), so it can be checked
# Rule 7: OpenAI or the knowledge database failing -> AssistantUnavailableError (503), never a crash

from dataclasses import dataclass

from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate

TOP_K = 3
MIN_QUESTION = 3
MAX_QUESTION = 500
DONT_KNOW = "I don't know based on the information I have."

# The instructions for the model (Rules 3-5). {context} and {question} are filled in for each
# question by LangChain's ChatPromptTemplate.
SYSTEM_PROMPT = f"""You are the SnackTrack assistant. SnackTrack is a London food delivery app for quick snacks.
Answer the customer's question using ONLY the facts in the context below.
- If the context does not contain the answer, reply with exactly: {DONT_KNOW}
- If the context answers only part of the question, answer that part and say clearly which part the information does not cover.
- Never invent numbers, prices, times, policies or promises that are not in the context.
- If the question is about allergies, end with: "Kitchens may handle other allergens. If you have a severe allergy, contact the restaurant before ordering."
- Keep it short and friendly: 1 to 4 sentences, plain British English.

Context:
{{context}}"""

PROMPT = ChatPromptTemplate.from_messages([
    ("system", SYSTEM_PROMPT),
    ("human", "{question}"),
])


class QuestionError(Exception):              # 400
    pass


class AssistantUnavailableError(Exception):  # 503
    pass


# What /api/assistant/ask sends back
@dataclass
class RagAnswer:
    answer: str
    sources: list[str]     # e.g. ["cancel-and-refunds.md > How refunds work"]


class RagService:
    # knowledge_store: finds chunks (KnowledgeStore, or a fake in the tests)
    # chat_model: a LangChain chat model (ChatOpenAI, or a fake in the tests)
    def __init__(self, knowledge_store, chat_model):
        self.knowledge_store = knowledge_store
        self.chat_model = chat_model    # NEW (R3): the agent reuses the same chat model
        # A LangChain "chain": prompt -> model -> plain text. The | joins the steps.
        self.chain = PROMPT | chat_model | StrOutputParser()

    def ask(self, question: str) -> RagAnswer:
        question = (question or "").strip()
        if not MIN_QUESTION <= len(question) <= MAX_QUESTION:                          # Rule 1
            raise QuestionError(f"Please ask a question of {MIN_QUESTION} to {MAX_QUESTION} characters")
        try:
            chunks = self.knowledge_store.search(question, k=TOP_K)                    # Rule 2
            # Each chunk on its own line, numbered, so the model can tell them apart
            context = "\n".join(f"[{n}] {chunk.text}" for n, chunk in enumerate(chunks, start=1))
            answer = self.chain.invoke({"context": context or "(nothing found)",
                                        "question": question}).strip()                # Rules 3-5
        except Exception as error:                                                     # Rule 7
            raise AssistantUnavailableError("The assistant is not available right now. "
                                            "Please try again in a minute.") from error
        # Rule 6: sources, once each, in the order they were found. A "don't know" has none.
        sources = []
        if answer != DONT_KNOW:
            for chunk in chunks:
                label = f"{chunk.source} > {chunk.heading}"
                if label not in sources:
                    sources.append(label)
        return RagAnswer(answer=answer, sources=sources)
