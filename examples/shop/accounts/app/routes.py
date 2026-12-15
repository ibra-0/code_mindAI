from fastapi import APIRouter

router = APIRouter()


@router.get("/users/{user_id}")
def account(user_id: int):
    return {"id": user_id}


@router.get("/limits/{user_id}")
def reservation_limit(user_id: int):
    return {"id": user_id, "max_items": 5}
