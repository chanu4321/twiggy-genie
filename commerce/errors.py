"""One error type for every refusal, so any client can explain it to its user."""

# Which HTTP status the REST routes use for each error code.
HTTP_STATUS = {
    "NOT_FOUND": 404,
    "DISH_NOT_FOUND": 404,
    "RESTAURANT_NOT_FOUND": 404,
    "ORDER_NOT_FOUND": 404,
    "PROFILE_MISSING": 400,
    "ALLERGEN_CONFLICT": 422,
    "DIET_CONFLICT": 422,
    "RESTAURANT_CLOSED": 422,
    "CART_HAS_OTHER_RESTAURANT": 409,
    "CART_EMPTY": 409,
    "INVALID_QUANTITY": 400,
    "CONFIRMATION_INVALID": 409,
    "CONFIRMATION_EXPIRED": 409,
    "CONFIRMATION_USED": 409,
    "CART_CHANGED": 409,
    "HIGH_VALUE_ACK_REQUIRED": 409,
    "CANNOT_CANCEL": 409,
}


class CommerceError(Exception):
    """A refusal with a machine-readable code and the details a client needs to explain it."""

    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def to_dict(self) -> dict:
        return {"error": self.code, "message": self.message, **self.details}

    @property
    def http_status(self) -> int:
        return HTTP_STATUS.get(self.code, 400)
