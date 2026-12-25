from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def bad_request(message: str) -> HTTPException:
    return HTTPException(400, message)


def forbidden(message: str = "You do not have access to this resource") -> HTTPException:
    return HTTPException(403, message)


def not_found(what: str) -> HTTPException:
    return HTTPException(404, f"{what} not found")


def conflict(message: str) -> HTTPException:
    return HTTPException(409, message)


async def invalid_input(_: Request, error: RequestValidationError) -> JSONResponse:
    """FastAPI's own answer, without the value that was sent. That may be a password, and half an
    emoji or NaN cannot be written into an answer, which would turn the refusal into an error 500."""
    problems = [{key: problem[key] for key in ("type", "loc", "msg")} for problem in error.errors()]
    return JSONResponse({"detail": problems}, 422)
