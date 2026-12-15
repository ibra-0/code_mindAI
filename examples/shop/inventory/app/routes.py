from fastapi import APIRouter
import requests

from .schemas import Reservation

router = APIRouter()


@router.post("/reservations")
def reserve_stock(item: Reservation):
    limit = requests.get(
        f"http://accounts:8000/v1/limits/{item.user_id}", timeout=3
    )
    limit.raise_for_status()
    return {"sku": item.sku, "limit": limit.json()}
