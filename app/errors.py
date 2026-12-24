class ServiceError(Exception):
    """Business-rule failure with a stable code for MCP and REST callers."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
