# security_headers.py (#12)
# A MIDDLEWARE: code that runs around EVERY request. It lets the route answer first,
# then adds a few security headers to the response before it goes back to the browser.
# The headers tell the BROWSER to be stricter, which blocks some common attacks:
#
#   X-Content-Type-Options: nosniff
#       "Trust the Content-Type I send, don't guess." Stops a browser treating an
#       uploaded text file as JavaScript and running it.
#   X-Frame-Options: DENY
#       "Never show this inside another site's <iframe>." Stops "clickjacking"
#       (a fake site showing ours invisibly on top and tricking clicks).
#   Referrer-Policy: strict-origin-when-cross-origin
#       When a link goes to ANOTHER site, only send our address (no paths/ids).
#   Strict-Transport-Security (HSTS) - only when the request came over https
#       "For the next year, only ever talk to this site over https."
#       Not sent on plain http (localhost), because browsers ignore it there and
#       it would only cause confusion in development.

from fastapi import Request

ONE_YEAR_IN_SECONDS = 31536000


async def add_security_headers(request: Request, call_next):
    response = await call_next(request)          # let the route (or CORS) answer first

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"

    # request.url.scheme is "https" or "http". (On AWS behind a load balancer,
    # uvicorn needs --proxy-headers so this shows the customer's https.)
    if request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = f"max-age={ONE_YEAR_IN_SECONDS}; includeSubDomains"

    return response
