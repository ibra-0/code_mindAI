from pydantic import BaseModel


class Charge(BaseModel):
    user_id: int
    amount: int
