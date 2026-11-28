"""FastAPI routes only: read input, call a service function, return a response."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Form, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import db, services
from app.services import ActionError

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")


def create_app(database_url: str | None = None) -> FastAPI:
    """App factory, so tests can pass their own database."""
    engine = db.make_engine(database_url or db.database_url())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.init_db(engine)
        yield

    app = FastAPI(title="Siivousvuorot demo", lifespan=lifespan)
    app.state.engine = engine
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
    app.add_exception_handler(ActionError, action_error_page)
    app.add_exception_handler(RequestValidationError, invalid_input_page)
    register_routes(app)
    return app


def register_routes(app: FastAPI) -> None:
    app.add_api_route("/", today_view, methods=["GET"], response_class=HTMLResponse)
    app.add_api_route("/cleaners/{cleaner_id}/sick", mark_sick, methods=["POST"])
    app.add_api_route("/shifts/{shift_id}/candidates", candidates_partial, methods=["GET"])
    app.add_api_route("/shifts/{shift_id}/assign", assign, methods=["POST"])
    app.add_api_route("/shifts/{shift_id}/reschedule", reschedule, methods=["POST"])
    app.add_api_route("/shifts/{shift_id}/cancel", cancel, methods=["POST"])
    app.add_api_route("/demo/reset", reset_demo, methods=["POST"])


def back_to_front_page() -> RedirectResponse:
    # 303 makes the browser follow with GET, so a refresh does not repeat the POST.
    return RedirectResponse("/", status_code=303)


# --- routes --------------------------------------------------------------

def today_view(request: Request) -> HTMLResponse:
    context = services.today_page(request.app.state.engine)
    return templates.TemplateResponse(request, "today.html", context)


def mark_sick(request: Request, cleaner_id: int) -> RedirectResponse:
    services.mark_cleaner_sick(request.app.state.engine, cleaner_id)
    return back_to_front_page()


def candidates_partial(request: Request, shift_id: int) -> HTMLResponse:
    view = services.replacement_candidates(request.app.state.engine, shift_id)
    return templates.TemplateResponse(request, "_candidates.html", {"view": view})


def assign(request: Request, shift_id: int, cleaner_id: Annotated[int, Form()]) -> RedirectResponse:
    services.assign_replacement(request.app.state.engine, shift_id, cleaner_id)
    return back_to_front_page()


def reschedule(
    request: Request, shift_id: int, start: Annotated[str, Form()], cleaner_id: Annotated[int, Form()]
) -> RedirectResponse:
    services.reschedule_shift(request.app.state.engine, shift_id, start, cleaner_id)
    return back_to_front_page()


def cancel(request: Request, shift_id: int) -> RedirectResponse:
    services.cancel_shift(request.app.state.engine, shift_id)
    return back_to_front_page()


def reset_demo(request: Request) -> RedirectResponse:
    services.reset_demo(request.app.state.engine)
    return back_to_front_page()


# --- error pages ---------------------------------------------------------

def error_page(request: Request, status_code: int, message: str) -> HTMLResponse:
    context = {"message": message}
    return templates.TemplateResponse(request, "error.html", context, status_code=status_code)


def action_error_page(request: Request, exc: ActionError) -> HTMLResponse:
    return error_page(request, exc.status_code, exc.message)


def invalid_input_page(request: Request, exc: RequestValidationError) -> HTMLResponse:
    return error_page(request, 400, "Virheellinen syöte. Tarkista valinta ja yritä uudelleen.")


app = create_app()
