"""Control centre web UI: server-rendered pages in English (/en/...) and French (/fr/...).

Sign-in with OIDC (``AUTH_MODE=oidc``), or the labelled demo mode with fictional users
(``AUTH_MODE=demo``: refuses to start unless bound internally and every tenant is
synthetic). Hub services receive internal tokens minted for the signed-in user.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from importlib.resources import files
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from control_centre import tenants
from control_centre.backends import BackendError
from control_centre.config import get_settings
from control_centre.i18n import LANGS, Translator
from control_centre.screens import (
    accesslog,
    breakglass,
    drafts,
    frameworks,
    impact,
    inventory,
    log,
    monitoring,
    policy,
    review,
    settings,
    signin,
)
from control_centre.web import LangDep, PrincipalDep, SignInRequiredError, env, render, signed_in
from govhub_shared.auth import TrustStore
from govhub_shared.auth.web import install

app = FastAPI(
    title="GovHub control centre (demo UI)",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.mount(
    "/static",
    StaticFiles(directory=str(files("control_centre").joinpath("static"))),
    name="static",
)

# Every screen needs a signed-in user (OIDC) or a demo-mode fictional user.
for screen_router in (
    policy, impact, review, log, inventory, drafts, settings, breakglass, accesslog, monitoring,
    frameworks,
):  # fmt: skip
    app.include_router(screen_router.router, dependencies=[Depends(signed_in)])
app.include_router(signin.router)
app.include_router(tenants.router)


def load_trust() -> None:
    """Public keys of the token issuers (services calling /internal/...)."""
    path = Path(get_settings().trust_file)
    if path.is_file():
        install(app, "control-centre", TrustStore.from_file(path))


load_trust()

# Nothing is ever loaded from another origin: the browser enforces it too.
CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)


def csp() -> str:
    """With OIDC sign-in, the "Sign in" form's redirect goes to the provider: browsers
    apply form-action to that redirect, so the provider's origin (and only it) is allowed
    as a form target. Nothing is ever loaded from it."""
    settings = get_settings()
    if settings.auth_mode != "oidc" or not settings.oidc_issuer:
        return CSP
    from urllib.parse import urlsplit

    issuer = urlsplit(settings.oidc_issuer)
    origin = f"{issuer.scheme}://{issuer.netloc}"
    return CSP.replace("form-action 'self'", f"form-action 'self' {origin}")


@app.middleware("http")
async def security_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = csp()
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def _lang_of(request: Request) -> str:
    first = request.url.path.strip("/").split("/", 1)[0]
    return first if first in LANGS else "en"


@app.exception_handler(BackendError)
def backend_error(request: Request, exc: BackendError) -> HTMLResponse:
    return render(
        request,
        _lang_of(request),
        "error.html",
        title_key="error.title",
        status_code=502 if exc.status is None or exc.status >= 500 else 400,
        error=exc,
    )


@app.exception_handler(SignInRequiredError)
def sign_in_required(request: Request, exc: SignInRequiredError) -> Response:
    return signin.sign_in_redirect(exc.lang, exc.next_path)


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/", response_class=HTMLResponse)
def choose_language() -> HTMLResponse:
    """Bilingual landing page: English | Français."""
    html = env.get_template("choose-language.html").render(
        en=Translator("en"),
        fr=Translator("fr"),
        t_en=Translator("en"),
        t_fr=Translator("fr"),
        auth_mode=get_settings().auth_mode,
    )
    return HTMLResponse(html)


@app.get("/{lang}/", response_class=HTMLResponse)
def home(request: Request, lang: LangDep, who: PrincipalDep) -> HTMLResponse:
    return render(request, lang, "home.html", title_key="home.title", screen="home")
