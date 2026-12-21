# tracing.py (RAG step R5)
# Switches on LangSmith TRACING for the assistant. A trace is a record of one question:
# every model call and tool call inside it, with its input, output, time taken and tokens.
# It is shown at smith.langchain.com, so we can see WHY the agent answered the way it did.
#
# LangChain and LangGraph send traces by themselves when they find these 3 ENVIRONMENT
# VARIABLES (settings the program can read): LANGSMITH_TRACING, LANGSMITH_API_KEY,
# LANGSMITH_PROJECT (and LANGSMITH_ENDPOINT for an EU account). Our settings come from .env through config.py, which does NOT put them
# into the environment, so this function copies them there.
#
# Rule 1: tracing is ON only when LANGSMITH_TRACING=true AND LANGSMITH_API_KEY is set in .env;
#         otherwise nothing is sent anywhere (and the tests never send anything)
# Rule 2: a project name passed in (e.g. "snacktrack-evaluation") wins over the one in .env,
#         so the evaluation runs are kept apart from real customer questions

import os

from langsmith import utils as langsmith_utils

from app.config import settings


# Returns True if tracing is now on
def turn_on_tracing(project: str | None = None) -> bool:
    if not (settings.langsmith_tracing and settings.langsmith_api_key):      # Rule 1
        return False
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = project or settings.langsmith_project  # Rule 2
    if settings.langsmith_endpoint:          # only for an EU (or other region) account
        os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    # LangSmith REMEMBERS (caches) environment variables the first time it reads them, so
    # forget what it read before, or it might keep thinking tracing is off
    langsmith_utils.get_env_var.cache_clear()
    return True
