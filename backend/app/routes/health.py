from fastapi import APIRouter

router = APIRouter(tags=["ops"])


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    """Report that the process is up. Does not check the database yet."""
    return {"status": "ok"}
