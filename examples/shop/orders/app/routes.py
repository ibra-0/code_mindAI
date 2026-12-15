from fastapi import APIRouter
import httpx

router = APIRouter()


@router.post("/orders")
async def place_order(user_id: int, sku: str, amount: int):
    async with httpx.AsyncClient() as client:
        payment = await client.post(
            "http://payments:8000/v1/charges",
            json={"user_id": user_id, "amount": amount},
        )
        payment.raise_for_status()
        stock = await client.post(
            "http://inventory:8000/v1/reservations",
            json={"user_id": user_id, "sku": sku},
        )
        stock.raise_for_status()
        return {"payment": payment.json(), "stock": stock.json()}
