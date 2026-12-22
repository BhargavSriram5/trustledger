import os
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app import app  # noqa: E402

PREFIX = "/api/index"


class StripPrefixMiddleware:
    """Remove the Vercel function path before Flask sees the request."""

    def __init__(self, wsgi_app, prefix=PREFIX):
        self.wsgi_app = wsgi_app
        self.prefix = prefix

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "") or "/"
        if path == self.prefix or path.startswith(self.prefix + "/"):
            environ["PATH_INFO"] = path[len(self.prefix):] or "/"
        return self.wsgi_app(environ, start_response)


app.wsgi_app = StripPrefixMiddleware(app.wsgi_app)


@app.errorhandler(404)
def _vercel_debug_404(error):
    from flask import request
    return (
        "debug404 path={!r} script_root={!r} url={!r}".format(
            request.path, request.script_root, request.url
        ),
        404,
    )
