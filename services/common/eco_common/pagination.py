"""One page format for every list endpoint: {"items": [...], "total": n, "limit": l, "offset": o}.

    @router.get("/things", response_model=Page[ThingOut])
    async def list_things(page: PageParams = Depends()) -> Page[ThingOut]:
        rows, total = ...  # query with page.limit / page.offset, and a count
        return Page.of(rows, total, page)
"""

from __future__ import annotations

from typing import Generic, Sequence, TypeVar

from fastapi import Query
from pydantic import BaseModel

T = TypeVar("T")

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
# Far past any real list, far below Postgres' bigint: a bigger offset is a 422, not a database
# error (it used to reach SQL and come back as a 500/502). docs/conventions.md#api-design
MAX_OFFSET = 10_000_000


class PageParams:
    """`limit` (1-200, default 50) and `offset` (0-10,000,000) query parameters."""

    def __init__(
        self,
        limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT, description="Items per page"),
        offset: int = Query(0, ge=0, le=MAX_OFFSET, description="Items to skip"),
    ) -> None:
        self.limit = limit
        self.offset = offset


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int

    @classmethod
    def of(cls, items: Sequence[T], total: int, params: PageParams) -> "Page[T]":
        return cls(items=list(items), total=total, limit=params.limit, offset=params.offset)
