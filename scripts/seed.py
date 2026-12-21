"""Load restaurants and dishes from data/ into the database. Safe to run again: rows are upserted by id.

Run: python -m scripts.seed   (needs DATABASE_URL)
"""

import json
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session

from database import get_engine
from guardrails import looks_like_injection, normalize_allergens
from models import Dish, Restaurant

DATA = Path(__file__).resolve().parent.parent / "data"


def restaurant_rows() -> list[dict]:
    rows = []
    for r in json.loads((DATA / "restaurants.json").read_text(encoding="utf-8")):
        description = r.get("description") or ""
        rows.append(
            {
                "id": r["id"],
                "name": r["name"],
                "city": r["city"],
                "cuisine": r["cuisine"],
                "description": description,
                "description_flagged": looks_like_injection(description),
                "lat": r["lat"],
                "lng": r["lng"],
                "rating": r["rating"],
                "open_hours": r.get("open_hours") or "",
                "is_open": bool(r["is_open"]),
                "price_band": r["price_band"],
            }
        )
    return rows


def dish_rows() -> list[dict]:
    return [
        {
            "id": d["id"],
            "restaurant_id": d["restaurant_id"],
            "name": d["name"],
            "veg_type": d["veg_type"],
            "jain_friendly": bool(d["jain_friendly"]),
            "spice_level": d["spice_level"],
            "allergens": normalize_allergens(d.get("allergens") or []),
            "price": d["price"],
            "prep_minutes": d["prep_minutes"],
            "rating": d.get("rating"),
        }
        for d in json.loads((DATA / "dishes.json").read_text(encoding="utf-8"))
    ]


def upsert(session: Session, model, rows: list[dict], chunk: int = 500) -> None:
    table = model.__table__
    for i in range(0, len(rows), chunk):
        stmt = insert(table).values(rows[i : i + chunk])
        stmt = stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={c.name: stmt.excluded[c.name] for c in table.columns if c.name != "id"},
        )
        session.exec(stmt)


def seed() -> dict:
    restaurants, dishes = restaurant_rows(), dish_rows()
    with Session(get_engine()) as session:
        upsert(session, Restaurant, restaurants)
        upsert(session, Dish, dishes)
        session.commit()
    flagged = [r["id"] for r in restaurants if r["description_flagged"]]
    return {"restaurants": len(restaurants), "dishes": len(dishes), "flagged": flagged}


if __name__ == "__main__":
    result = seed()
    print(f"seeded {result['restaurants']} restaurants, {result['dishes']} dishes; "
          f"flagged descriptions: {', '.join(result['flagged'])}")
