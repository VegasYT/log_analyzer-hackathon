from pydantic import BaseModel
from datetime import datetime


class UserBase(BaseModel):
    tg_id: int


class UserCreate(UserBase):
    pass


class User(UserBase):
    created_at: datetime
    
    class Config:
        from_attributes = True
