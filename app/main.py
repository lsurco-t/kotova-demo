"""FastAPI routes only: read input, call functions, return a response."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import db
from app.clock import local_today
from app.schedule import build_day_rows, finnish_date, summarize_day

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
    app.add_api_route("/", today_view, methods=["GET"], response_class=HTMLResponse)
    return app


def today_view(request: Request) -> HTMLResponse:
    engine = request.app.state.engine
    day = local_today()
    shifts = db.load_shifts_for_day(engine, day)
    rows = build_day_rows(shifts, db.load_sites(engine), db.load_cleaners(engine))
    context = {"day_label": finnish_date(day), "rows": rows, "summary": summarize_day(rows)}
    return templates.TemplateResponse(request, "today.html", context)


app = create_app()
