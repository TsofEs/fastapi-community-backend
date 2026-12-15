
class AppException(Exception):
    def __init__(self, message: str, code: str, status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)

# 请求错误
class BadRequestError(AppException):
    def __init__(self, message: str = "请求错误", code: str = "Bad_Request"):
        super().__init__(message, code, status_code=400)

# 未认证错误
class UnauthorizedError(AppException):
    def __init__(self, message: str = "权限未认证", code: str = "Unauthorized_Error"):
        super().__init__(message, code, status_code=401)

# 权限错误
class PermissionError(AppException):
    def __init__(self, message: str = "权限错误", code: str = "Permission_Error"):
        super().__init__(message, code, status_code=403)

# 资源错误
class NotFoundError(AppException):
    def __init__(self, message: str = "资源错误", code: str = "NotFound_Error"):
        super().__init__(message, code, status_code=404)

# 资源冲突
class ConflictError(AppException):
    def __init__(self, message: str = "资源冲突", code: str = "Conflict_Error"):
        super().__init__(message, code, status_code=409)