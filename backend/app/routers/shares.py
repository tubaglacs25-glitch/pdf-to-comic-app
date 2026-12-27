import sqlite3

from fastapi import APIRouter, Depends, Response
from fastapi import status as http_status

from ..db import get_db
from ..schemas import ShareCreateRequest, ShareOut, ShareViewOut
from ..services import shares

router = APIRouter(tags=["shares"])


@router.post("/comics/{comic_id}/share", response_model=ShareOut)
def create_share(
    comic_id: str,
    response: Response,
    payload: ShareCreateRequest | None = None,
    db: sqlite3.Connection = Depends(get_db),
) -> ShareOut:
    level = payload.level if payload is not None else "little"
    share, created = shares.create_share(db, comic_id, level)
    response.status_code = (
        http_status.HTTP_201_CREATED if created else http_status.HTTP_200_OK
    )
    return ShareOut(**share)


@router.delete(
    "/comics/{comic_id}/share",
    status_code=http_status.HTTP_204_NO_CONTENT,
    response_class=Response,
)
def delete_share(
    comic_id: str, db: sqlite3.Connection = Depends(get_db)
) -> Response:
    shares.delete_share(db, comic_id)
    return Response(status_code=http_status.HTTP_204_NO_CONTENT)


@router.get("/share/{token}", response_model=ShareViewOut)
def read_share(token: str, db: sqlite3.Connection = Depends(get_db)) -> ShareViewOut:
    return ShareViewOut(**shares.read_share(db, token))
