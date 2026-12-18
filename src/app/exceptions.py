class CoffeeApiError(Exception):
    """Ошибка клиента или внешнего API с машиночитаемым видом ошибки."""

    def __init__(
        self,
        message: str,
        *,
        kind: str = "api",
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.status_code = status_code


class CoffeeNotFoundError(CoffeeApiError):
    """Ресурс не найден (ожидаемый HTTP 404)."""
