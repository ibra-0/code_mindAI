from fastapi import APIRouter
import httpx

from .schemas import Charge

router = APIRouter()


@router.post("/charges")
async def create_charge(charge: Charge):
    async with httpx.AsyncClient() as client:
        account = await client.get(
            f"http://accounts:8000/v1/users/{charge.user_id}"
        )
        account.raise_for_status()
    return {"amount": charge.amount, "status": "simulated"}
