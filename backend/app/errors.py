class AppError(Exception):
    """Foydalanuvchiga ko'rsatiladigan xato."""
    def __init__(self, message: str, status: int = 400, code: str = "error"):
        super().__init__(message)
        self.message, self.status, self.code = message, status, code


def not_found(what: str) -> AppError:
    return AppError(f"{what} topilmadi", 404, "not_found")
