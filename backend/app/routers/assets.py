from fastapi import APIRouter, Response

from ..services.assets import get_manifest

router = APIRouter(tags=["assets"])


@router.get("/assets/manifest")
def asset_manifest(response: Response) -> dict:
    # The manifest only changes when assets are rebuilt and redeployed.
    response.headers["Cache-Control"] = "public, max-age=300"
    return get_manifest()
