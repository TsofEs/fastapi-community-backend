
class AppException(Exception):
    def __init__(self, detail: str, status_code: int = 400):
        self.detail = detail
        self.status_code = status_code

# 请求错误
class BadRequestError(AppException):
    def __init__(self, detail: str = "请求错误"):
        super().__init__(detail, status_code=400)

# 权限错误
class PermissionError(AppException):
    def __init__(self, detail: str = "权限错误"):
        super().__init__(detail, status_code=403)

# 资源错误
class NotFoundError(AppException):
    def __init__(self, detail: str = "资源错误"):
        super().__init__(detail, status_code=404)

# 资源冲突
class ConflictError(AppException):
    def __init__(self, detail: str = "资源冲突"):
        super().__init__(detail, status_code=409)