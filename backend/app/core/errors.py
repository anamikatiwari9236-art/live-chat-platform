from fastapi import HTTPException


def bad_request(message: str) -> HTTPException:
    return HTTPException(400, message)


def forbidden(message: str = "You do not have access to this resource") -> HTTPException:
    return HTTPException(403, message)


def not_found(what: str) -> HTTPException:
    return HTTPException(404, f"{what} not found")


def conflict(message: str) -> HTTPException:
    return HTTPException(409, message)
