"""FastAPI routes only: read input, call a service function, return a response."""

import logging
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Form, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import clock, db, services
from app.services import ActionError
from app.workflow import CLIENT_ANSWERS

BASE_DIR = Path(__file__).parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
logger = logging.getLogger("uvicorn.error")  # uvicorn's logger, so the line shows in the server log


def create_app(database_url: str | None = None) -> FastAPI:
    """App factory, so tests can pass their own database."""
    engine = db.make_engine(database_url or db.database_url())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("Database: %s", db.describe_database(engine))
        db.init_db(engine, clock.local_today())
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
    app.add_api_route("/shifts/{shift_id}/assign", assign, methods=["POST"])
    app.add_api_route("/shifts/{shift_id}/reschedule", reschedule, methods=["POST"])
    app.add_api_route("/shifts/{shift_id}/cancel", cancel, methods=["POST"])
    app.add_api_route("/shifts/{shift_id}/cleaner-answer", cleaner_answer, methods=["POST"])
    app.add_api_route("/shifts/{shift_id}/client-answer", client_answer, methods=["POST"])
    app.add_api_route("/demo/reset", reset_demo, methods=["POST"])


def back_to_day(day: date) -> RedirectResponse:
    # 303 makes the browser follow with GET, so a refresh does not repeat the POST.
    return RedirectResponse(f"/?day={day.isoformat()}", status_code=303)


def back_to_shift(shift_id: int, day: date) -> RedirectResponse:
    """After an offer, keep the drawer open: the next step is sending the message and recording the answer."""
    return RedirectResponse(f"/?day={day.isoformat()}&shift={shift_id}", status_code=303)


# --- routes --------------------------------------------------------------

# Ids are database integers: a number too big for the database gets the 400 page instead of a crash.
IdPath = Annotated[int, PathParam(ge=1, le=db.MAX_INT)]
IdForm = Annotated[int, Form(ge=1, le=db.MAX_INT)]
IdQuery = Annotated[int | None, Query(ge=1, le=db.MAX_INT)]

def today_view(
    request: Request, day: date | None = None, shift: IdQuery = None, cleaner: IdQuery = None
) -> HTMLResponse:
    context = services.today_page(request.app.state.engine, day=day, shift_id=shift, cleaner_id=cleaner)
    return templates.TemplateResponse(request, "today.html", context)


def mark_sick(request: Request, cleaner_id: IdPath, day: Annotated[date, Form()]) -> RedirectResponse:
    """Mark the cleaner sick for one day (the form sends the day shown)."""
    return back_to_day(services.mark_cleaner_sick(request.app.state.engine, cleaner_id, day))


# Every shift form sends `version`: the shift version the page showed (see Shift.version).
Version = Annotated[int, Form(ge=1, le=db.MAX_INT)]


def assign(
    request: Request, shift_id: IdPath, version: Version, cleaner_id: IdForm
) -> RedirectResponse:
    """Offer the shift to a replacement at its own time."""
    day = services.offer_shift(request.app.state.engine, shift_id, version, cleaner_id)
    return back_to_shift(shift_id, day)


def reschedule(
    request: Request, shift_id: IdPath, version: Version, start: Annotated[str, Form()],
    cleaner_id: IdForm,
) -> RedirectResponse:
    """Offer the shift to a replacement at another time."""
    day = services.offer_shift(request.app.state.engine, shift_id, version, cleaner_id, start)
    return back_to_shift(shift_id, day)


def cleaner_answer(
    request: Request, shift_id: IdPath, version: Version, answer: Annotated[Literal["yes", "no"], Form()]
) -> RedirectResponse:
    engine = request.app.state.engine
    return back_to_day(services.record_cleaner_answer(engine, shift_id, version, accepted=answer == "yes"))


def client_answer(
    request: Request, shift_id: IdPath, version: Version, answer: Annotated[Literal[CLIENT_ANSWERS], Form()]
) -> RedirectResponse:
    return back_to_day(services.record_client_answer(request.app.state.engine, shift_id, version, answer))


def cancel(request: Request, shift_id: IdPath, version: Version) -> RedirectResponse:
    return back_to_day(services.cancel_shift(request.app.state.engine, shift_id, version))


def reset_demo(request: Request) -> RedirectResponse:
    services.reset_demo(request.app.state.engine)
    return RedirectResponse("/", status_code=303)


# --- error pages ---------------------------------------------------------

def error_page(request: Request, status_code: int, message: str, back_url: str = "/") -> HTMLResponse:
    context = {"message": message, "back_url": back_url}
    return templates.TemplateResponse(request, "error.html", context, status_code=status_code)


def action_error_page(request: Request, exc: ActionError) -> HTMLResponse:
    return error_page(request, exc.status_code, exc.message, exc.back_url)


def invalid_input_page(request: Request, exc: RequestValidationError) -> HTMLResponse:
    return error_page(request, 400, "Virheellinen syöte. Tarkista valinta ja yritä uudelleen.")


app = create_app()
