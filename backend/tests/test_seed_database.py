"""Tests for scripts/seed_database.py using temporary files (never touching backend/data/)."""

import csv
import json
from pathlib import Path

from sqlalchemy.orm import Session

from scripts.seed_database import seed_database


def test_seed_missing_files_reports_clearly(db_session: Session, tmp_path: Path) -> None:
    empty_dir = tmp_path / "empty_dataset"
    empty_dir.mkdir()
    report = seed_database(db_session, empty_dir)
    assert report["status"] == "missing_files"
    assert len(report["missing_files"]) == 2
    assert report["restaurants"]["db_total"] == 0
    assert report["dishes"]["db_total"] == 0


def test_seed_idempotent_fk_validation_and_format_comparison(
    db_session: Session, tmp_path: Path
) -> None:
    data_dir = tmp_path / "dataset"
    data_dir.mkdir()

    restaurants = [
        {
            "id": "R001",
            "name": "Seed Rest One",
            "city": "Bengaluru",
            "cuisine": "Indian",
            "description": "Nice food",
            "lat": 12.97,
            "lng": 77.59,
            "rating": 4.4,
            "open_hours": "10:00-22:00",
            "is_open": True,
            "price_band": "medium",
        }
    ]
    dishes = [
        {
            "id": "D0001",
            "restaurant_id": "R001",
            "name": "Dal Fry",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": "mild",
            "allergens": [],
            "price": 190.0,
            "prep_minutes": 15,
            "rating": 4.5,
        },
        {
            "id": "D9999",
            "restaurant_id": "R999",  # Orphan FK -> must be skipped & reported
            "name": "Orphan Dish",
            "veg_type": "veg",
            "jain_friendly": False,
            "spice_level": "mild",
            "allergens": [],
            "price": 100.0,
            "prep_minutes": 10,
            "rating": 3.0,
        },
    ]

    (data_dir / "restaurants.json").write_text(json.dumps(restaurants), encoding="utf-8")
    (data_dir / "dishes.json").write_text(json.dumps(dishes), encoding="utf-8")
    (data_dir / "intents.json").write_text(json.dumps([{"intent": "order_food"}]), encoding="utf-8")

    # Also write CSV to test format comparison (JSON should be chosen; CSV ignored for import)
    with (data_dir / "restaurants.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(restaurants[0].keys()))
        writer.writeheader()
        writer.writerow(restaurants[0])

    first = seed_database(db_session, data_dir)
    assert first["status"] == "ok"
    assert first["intents_present"] is True
    assert first["comparisons"]["restaurants"]["selected_format"] == "json"
    assert first["restaurants"]["inserted"] == 1
    assert first["restaurants"]["db_total"] == 1
    assert first["dishes"]["inserted"] == 1
    assert first["dishes"]["skipped"] == 1
    assert first["dishes"]["db_total"] == 1

    # Second run must be idempotent (0 inserted, 1 updated, totals unchanged)
    second = seed_database(db_session, data_dir)
    assert second["restaurants"]["inserted"] == 0
    assert second["restaurants"]["updated"] == 1
    assert second["restaurants"]["db_total"] == 1
    assert second["dishes"]["inserted"] == 0
    assert second["dishes"]["updated"] == 1
    assert second["dishes"]["db_total"] == 1
