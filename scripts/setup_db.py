"""Create every table. Safe to run on each deploy: existing tables are left alone.

Run: python -m scripts.setup_db   (needs DATABASE_URL)
"""

from database import create_tables

if __name__ == "__main__":
    create_tables()
    print("tables ready")
