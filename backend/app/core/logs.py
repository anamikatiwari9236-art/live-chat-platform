"""One log format for the whole backend, with the time in front of every line."""
import logging

from app.core.config import get_settings


def setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # Only for our own code: at DEBUG, libraries would also print what they send, such as tokens.
    logging.getLogger("app").setLevel(get_settings().log_level.upper())
    # Uvicorn prints lines without the time. Let them go through our format instead.
    uvicorn = logging.getLogger("uvicorn")
    uvicorn.handlers.clear()
    uvicorn.propagate = True
