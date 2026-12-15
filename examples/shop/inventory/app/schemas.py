from pydantic import BaseModel


class Reservation(BaseModel):
    sku: str
    user_id: int
