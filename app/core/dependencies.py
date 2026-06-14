from fastapi import Query
from typing import Optional, Tuple


def get_pagination_params(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
) -> Tuple[int, int]:
    skip = (page - 1) * page_size
    return skip, page_size


def get_sort_params(
    sort_by: Optional[str] = Query(None, description="排序字段"),
    sort_order: Optional[str] = Query("desc", pattern="^(asc|desc)$", description="排序方式"),
) -> Tuple[Optional[str], str]:
    return sort_by, sort_order
