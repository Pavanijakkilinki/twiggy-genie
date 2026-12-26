"""Idempotently run safe DB migrations and ensure every restaurant has an owner account.

Run from backend/ or repo root:
    python backend/scripts/seed_owners.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal, init_db
from app.services.owner_service import DEMO_OWNERS, seed_all_restaurant_owners


def main() -> None:
    init_db()
    with SessionLocal() as db:
        created, skipped = seed_all_restaurant_owners(db)
        print(f"Restaurant owners ensured: created={created}, skipped={skipped}")
        print("Account pattern: owner.<restaurant_id_lower>@twiggygenie.demo / Owner@123")
        print("Featured accounts:")
        for spec in DEMO_OWNERS:
            print(
                f"  - {spec['restaurant_id']} ({spec['name']}): "
                f"{spec['email']} / {spec['password']}"
            )


if __name__ == "__main__":
    main()
