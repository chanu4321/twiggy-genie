"""Restaurants and dishes, seeded from the dataset. Ids are kept as given (R001, D0001)."""

from typing import Optional

from sqlmodel import Field, SQLModel

from models._types import text_list_field


class Restaurant(SQLModel, table=True):
    __tablename__ = "restaurants"
    id: str = Field(primary_key=True)
    name: str
    city: str = Field(index=True)
    cuisine: str
    description: str = ""
    description_flagged: bool = False  # set by the injection scan at seed time
    lat: float
    lng: float
    rating: float
    open_hours: str = ""  # shown only; is_open decides
    is_open: bool = True
    price_band: int


class Dish(SQLModel, table=True):
    __tablename__ = "dishes"
    id: str = Field(primary_key=True)
    restaurant_id: str = Field(foreign_key="restaurants.id", index=True)
    name: str
    veg_type: str  # veg | egg | nonveg
    jain_friendly: bool = False
    spice_level: int
    allergens: list[str] = text_list_field()
    price: int  # rupees
    prep_minutes: int
    rating: Optional[float] = None
