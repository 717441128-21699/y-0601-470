from typing import Any, Dict, List, Optional, Generic, TypeVar
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse

T = TypeVar("T")


class ResponseModel(BaseModel, Generic[T]):
    code: int = Field(200, description="响应状态码")
    message: str = Field("操作成功", description="响应消息")
    data: Optional[T] = Field(None, description="响应数据")


class PaginatedResponse(BaseModel, Generic[T]):
    items: List[T] = Field(..., description="数据列表")
    total: int = Field(..., description="总记录数")
    page: int = Field(..., description="当前页码")
    page_size: int = Field(..., description="每页数量")
    total_pages: int = Field(..., description="总页数")


def success_response(data: Any = None, message: str = "操作成功", code: int = 200) -> Dict[str, Any]:
    return {"code": code, "message": message, "data": data}


def error_response(message: str = "操作失败", code: int = 400, data: Any = None) -> Dict[str, Any]:
    return {"code": code, "message": message, "data": data}


def paginated_response(
    items: List[Any],
    total: int,
    page: int,
    page_size: int,
    message: str = "查询成功",
) -> Dict[str, Any]:
    return {
        "code": 200,
        "message": message,
        "data": {
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": (total + page_size - 1) // page_size if page_size > 0 else 0,
        },
    }
