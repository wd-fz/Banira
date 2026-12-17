"""Teacher-only Streamable HTTP and browser consent on the teaching origin."""

from .account import account
from .oauth import public
from .transport import rpc


def register(app, csrf):
    # Neither transport accepts a browser session as a credential. Management
    # and approval routes remain under the normal origin and CSRF checks.
    for bp in (public, rpc):
        csrf.exempt(bp)
        app.register_blueprint(bp)
    app.register_blueprint(account, url_prefix="/api/v1/me/mcp")
