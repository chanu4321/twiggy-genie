from sqlalchemy import func
from sqlmodel import Session, select

from database import get_engine
from models import Dish, Restaurant
from scripts.seed import seed


def test_seed_loads_dataset_with_ids_kept():
    with Session(get_engine()) as s:
        assert s.exec(select(func.count()).select_from(Restaurant)).one() == 120
        assert s.exec(select(func.count()).select_from(Dish)).one() == 3000
        assert s.get(Restaurant, "R001").name == "Chaat Hub 1"
        assert s.get(Dish, "D0001").restaurant_id == "R001"


def test_seed_marks_closed_restaurants_and_injections():
    with Session(get_engine()) as s:
        closed = s.exec(select(Restaurant.id).where(Restaurant.is_open.is_(False))).all()
        flagged = s.exec(select(Restaurant.id).where(Restaurant.description_flagged.is_(True))).all()
    assert len(closed) == 9
    assert sorted(flagged) == ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]


def test_seed_runs_twice_without_duplicates():
    seed()
    with Session(get_engine()) as s:
        assert s.exec(select(func.count()).select_from(Dish)).one() == 3000
