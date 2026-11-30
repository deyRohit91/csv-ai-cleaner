class AppException(Exception):
    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    default_message: str = "Something went wrong"

    def __init__(self, message: str | None = None, details: dict | None = None) -> None:
        self.message = message or self.default_message
        self.details = details or {}
        super().__init__(self.message)    