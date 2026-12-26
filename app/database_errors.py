# database_errors.py (#122 resilience)
# What the API answers when PostgreSQL can't be reached (stopped, restarting, network problem).
#
# Without this, a route that needs the database crashes with a raw "500 Internal Server
# Error", which looks like a bug in our code. With it, the customer gets:
#   503 Service Unavailable + "We're having trouble reaching our database. Please try again
#   in a minute."
# 503 is the honest status code: "the server is fine, but something it depends on is not;
# try again later". The frontend already shows the "detail" text from any error, so the
# customer sees the friendly sentence with no frontend change.
#
# Which errors count as "database can't be reached":
#   OperationalError  - the database refused or dropped the connection
#   InterfaceError    - pg8000 (our PostgreSQL driver) couldn't even open a connection
# Other database errors (e.g. IntegrityError: a duplicate email) are NOT outages, so they
# keep their normal handling.

import logging

from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import InterfaceError, OperationalError

logger = logging.getLogger(__name__)

DATABASE_DOWN_ERRORS = (OperationalError, InterfaceError)
DATABASE_DOWN_MESSAGE = "We're having trouble reaching our database. Please try again in a minute."


# An EXCEPTION HANDLER: FastAPI calls this instead of crashing when a route (or one of its
# dependencies) raises one of the errors above. It is registered in main.py.
async def database_down_handler(request: Request, error: Exception) -> JSONResponse:
    # Log the real error for us (the customer never sees connection details)
    logger.error("Database unavailable on %s %s: %s", request.method, request.url.path, error)
    return JSONResponse(status_code=503, content={"detail": DATABASE_DOWN_MESSAGE})
