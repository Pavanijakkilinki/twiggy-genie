"""Idempotent dataset seeding script for Twiggy Genie.

Reads the real challenge dataset files (restaurants and dishes) from
backend/data/ (or a directory passed via --data-dir), validates every record,
preserves exact original IDs (e.g., R001–R120 and D0001–D3000), and upserts
them into SQLite without creating duplicates.

Rules enforced:
- If both JSON and CSV exist for a dataset, compares their record counts and
  picks JSON as the single authoritative source (never imports both).
- Never imports intents.json as restaurant or dish records.
- Never invents missing dataset values; invalid rows are skipped and reported.
- If required dataset files are missing, stops cleanly and prints what is missing.

Usage:
    cd backend
    python -m scripts.seed_database
    python -m scripts.seed_database --data-dir ./data
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Allow running directly as `python scripts/seed_database.py` from backend/
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal, init_db
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.utils.sanitization import normalize_allergens, normalize_veg_type


def _parse_bool(value: Any, default: Optional[bool] = None) -> Optional[bool]:
    """Parse boolean values safely from JSON or CSV representations."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y", "open"}:
        return True
    if text in {"false", "0", "no", "n", "closed"}:
        return False
    raise ValueError(f"Cannot parse boolean value: {value!r}")


def _parse_float(value: Any, required: bool = False, field_name: str = "field") -> Optional[float]:
    """Parse float values without inventing missing numbers."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if required:
            raise ValueError(f"Missing required numeric field '{field_name}'.")
        return None
    return float(value)


def _parse_int(value: Any, required: bool = False, field_name: str = "field") -> Optional[int]:
    """Parse integer values without inventing missing numbers."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        if required:
            raise ValueError(f"Missing required integer field '{field_name}'.")
        return None
    return int(float(value))


def _parse_allergens(value: Any) -> List[str]:
    """Parse allergens from JSON list, JSON-encoded string, or delimited CSV text."""
    if value is None:
        return []
    if isinstance(value, list):
        return normalize_allergens(value)
    text = str(value).strip()
    if not text or text.lower() in {"none", "null", "[]"}:
        return []
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return normalize_allergens(parsed)
        except json.JSONDecodeError:
            pass
    # Split common CSV delimiters (semicolon, pipe, or comma)
    sep = ";" if ";" in text else ("|" if "|" in text else ",")
    return normalize_allergens(text.split(sep))


def _load_json_records(path: Path) -> List[Dict[str, Any]]:
    """Load a list of dicts from a JSON file (supports wrapped dict payloads too)."""
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        # Support common wrappers like {"restaurants": [...]} or {"dishes": [...]}
        for key in ("restaurants", "dishes", "data", "items", "records"):
            if isinstance(data.get(key), list):
                return data[key]
    raise ValueError(f"Unexpected JSON structure in {path.name}: expected a list of objects.")


def _load_csv_records(path: Path) -> List[Dict[str, Any]]:
    """Load a list of dicts from a CSV file."""
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return [dict(row) for row in reader]


def _pick_source_file(
    data_dir: Path, base_name: str
) -> Tuple[Optional[Path], Optional[str], Dict[str, Any]]:
    """Choose a single source file for a dataset, comparing JSON vs CSV if both exist."""
    json_path = data_dir / f"{base_name}.json"
    csv_path = data_dir / f"{base_name}.csv"
    comparison: Dict[str, Any] = {
        "dataset": base_name,
        "json_exists": json_path.exists(),
        "csv_exists": csv_path.exists(),
        "json_count": None,
        "csv_count": None,
        "selected": None,
        "selected_format": None,
    }

    if json_path.exists():
        comparison["json_count"] = len(_load_json_records(json_path))
    if csv_path.exists():
        comparison["csv_count"] = len(_load_csv_records(csv_path))

    if json_path.exists():
        comparison["selected"] = str(json_path)
        comparison["selected_format"] = "json"
        return json_path, "json", comparison
    if csv_path.exists():
        comparison["selected"] = str(csv_path)
        comparison["selected_format"] = "csv"
        return csv_path, "csv", comparison
    return None, None, comparison


def _extract_restaurant(record: Dict[str, Any]) -> Dict[str, Any]:
    """Validate and normalize one restaurant record without inventing missing values."""
    rest_id = str(record.get("id") or record.get("restaurant_id") or "").strip()
    if not rest_id:
        raise ValueError("Missing restaurant id.")

    name = str(record.get("name") or "").strip()
    if not name:
        raise ValueError(f"Restaurant {rest_id}: missing name.")

    city = str(record.get("city") or "").strip()
    if not city:
        raise ValueError(f"Restaurant {rest_id}: missing city.")

    cuisine = record.get("cuisine")
    if isinstance(cuisine, list):
        cuisine_str = ", ".join(str(c).strip() for c in cuisine if str(c).strip())
    else:
        cuisine_str = str(cuisine or "").strip()
    if not cuisine_str:
        raise ValueError(f"Restaurant {rest_id}: missing cuisine.")

    lat = _parse_float(record.get("lat"), required=True, field_name="lat")
    lng = _parse_float(record.get("lng"), required=True, field_name="lng")
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        raise ValueError(f"Restaurant {rest_id}: invalid coordinates ({lat}, {lng}).")

    rating = _parse_float(record.get("rating"), required=False, field_name="rating")
    is_open = _parse_bool(record.get("is_open"), default=True)

    open_hours_raw = record.get("open_hours")
    open_hours = str(open_hours_raw).strip() if open_hours_raw is not None and str(open_hours_raw).strip() else None

    price_band_raw = record.get("price_band")
    price_band = str(price_band_raw).strip() if price_band_raw is not None and str(price_band_raw).strip() else None

    description_raw = record.get("description")
    description = str(description_raw) if description_raw is not None else None

    return {
        "id": rest_id,
        "name": name,
        "city": city,
        "cuisine": cuisine_str,
        "description": description,
        "lat": lat,
        "lng": lng,
        "rating": rating,
        "open_hours": open_hours,
        "is_open": bool(is_open),
        "price_band": price_band,
    }


def _extract_dish(record: Dict[str, Any], valid_restaurant_ids: set[str]) -> Dict[str, Any]:
    """Validate and normalize one dish record without inventing missing values."""
    dish_id = str(record.get("id") or record.get("dish_id") or "").strip()
    if not dish_id:
        raise ValueError("Missing dish id.")

    restaurant_id = str(record.get("restaurant_id") or "").strip()
    if not restaurant_id:
        raise ValueError(f"Dish {dish_id}: missing restaurant_id.")
    if restaurant_id not in valid_restaurant_ids:
        raise ValueError(f"Dish {dish_id}: restaurant_id '{restaurant_id}' does not exist.")

    name = str(record.get("name") or "").strip()
    if not name:
        raise ValueError(f"Dish {dish_id}: missing name.")

    veg_type = normalize_veg_type(record.get("veg_type"))
    jain_friendly = _parse_bool(record.get("jain_friendly"), default=False)

    price = _parse_float(record.get("price"), required=True, field_name="price")
    if price < 0:
        raise ValueError(f"Dish {dish_id}: negative price {price}.")

    prep_minutes = _parse_int(record.get("prep_minutes"), required=True, field_name="prep_minutes")
    if prep_minutes < 0:
        raise ValueError(f"Dish {dish_id}: negative prep_minutes {prep_minutes}.")

    rating = _parse_float(record.get("rating"), required=False, field_name="rating")
    is_available = _parse_bool(record.get("is_available"), default=True)

    spice_raw = record.get("spice_level")
    spice_level = str(spice_raw).strip().lower() if spice_raw is not None and str(spice_raw).strip() else None

    allergens = _parse_allergens(record.get("allergens"))

    return {
        "id": dish_id,
        "restaurant_id": restaurant_id,
        "name": name,
        "veg_type": veg_type,
        "jain_friendly": bool(jain_friendly),
        "spice_level": spice_level,
        "allergens": allergens,
        "price": price,
        "prep_minutes": prep_minutes,
        "rating": rating,
        "is_available": bool(is_available),
    }


def seed_database(db: Session, data_dir: Path) -> Dict[str, Any]:
    """Import restaurants and dishes from data_dir into db idempotently.

    Returns a structured report dict with counts, comparisons, and errors.
    """
    report: Dict[str, Any] = {
        "data_dir": str(data_dir),
        "status": "ok",
        "missing_files": [],
        "comparisons": {},
        "intents_present": (data_dir / "intents.json").exists(),
        "restaurants": {"inserted": 0, "updated": 0, "skipped": 0, "errors": [], "db_total": 0},
        "dishes": {"inserted": 0, "updated": 0, "skipped": 0, "errors": [], "db_total": 0},
    }

    if not data_dir.exists():
        report["status"] = "missing_files"
        report["missing_files"].extend(["restaurants.json / restaurants.csv", "dishes.json / dishes.csv"])
        return report

    rest_path, rest_fmt, rest_cmp = _pick_source_file(data_dir, "restaurants")
    dish_path, dish_fmt, dish_cmp = _pick_source_file(data_dir, "dishes")
    report["comparisons"]["restaurants"] = rest_cmp
    report["comparisons"]["dishes"] = dish_cmp

    if rest_path is None:
        report["missing_files"].append("restaurants.json or restaurants.csv")
    if dish_path is None:
        report["missing_files"].append("dishes.json or dishes.csv")

    if report["missing_files"]:
        report["status"] = "missing_files"
        return report

    # Load from the single chosen format per dataset
    raw_restaurants = _load_json_records(rest_path) if rest_fmt == "json" else _load_csv_records(rest_path)
    raw_dishes = _load_json_records(dish_path) if dish_fmt == "json" else _load_csv_records(dish_path)

    # 1. Upsert restaurants first
    seen_rest_ids: set[str] = set()
    existing_rest_map = {
        r.id: r for r in db.scalars(select(Restaurant)).all()
    }

    for idx, raw in enumerate(raw_restaurants, start=1):
        try:
            payload = _extract_restaurant(raw)
        except Exception as exc:
            report["restaurants"]["skipped"] += 1
            report["restaurants"]["errors"].append(f"Row {idx}: {exc}")
            continue

        rid = payload["id"]
        if rid in seen_rest_ids:
            report["restaurants"]["skipped"] += 1
            report["restaurants"]["errors"].append(f"Row {idx}: Duplicate restaurant id '{rid}' skipped.")
            continue
        seen_rest_ids.add(rid)

        if rid in existing_rest_map:
            rest_obj = existing_rest_map[rid]
            for key, val in payload.items():
                setattr(rest_obj, key, val)
            report["restaurants"]["updated"] += 1
        else:
            rest_obj = Restaurant(**payload)
            db.add(rest_obj)
            existing_rest_map[rid] = rest_obj
            report["restaurants"]["inserted"] += 1

    db.commit()

    valid_restaurant_ids = set(existing_rest_map.keys())

    # 2. Upsert dishes validating restaurant_id FK
    seen_dish_ids: set[str] = set()
    existing_dish_map = {
        d.id: d for d in db.scalars(select(Dish)).all()
    }

    for idx, raw in enumerate(raw_dishes, start=1):
        try:
            payload = _extract_dish(raw, valid_restaurant_ids)
        except Exception as exc:
            report["dishes"]["skipped"] += 1
            report["dishes"]["errors"].append(f"Row {idx}: {exc}")
            continue

        did = payload["id"]
        if did in seen_dish_ids:
            report["dishes"]["skipped"] += 1
            report["dishes"]["errors"].append(f"Row {idx}: Duplicate dish id '{did}' skipped.")
            continue
        seen_dish_ids.add(did)

        if did in existing_dish_map:
            dish_obj = existing_dish_map[did]
            for key, val in payload.items():
                setattr(dish_obj, key, val)
            report["dishes"]["updated"] += 1
        else:
            dish_obj = Dish(**payload)
            db.add(dish_obj)
            existing_dish_map[did] = dish_obj
            report["dishes"]["inserted"] += 1

    db.commit()

    # 3. Verify final DB counts
    report["restaurants"]["db_total"] = db.scalar(select(func.count(Restaurant.id))) or 0
    report["dishes"]["db_total"] = db.scalar(select(func.count(Dish.id))) or 0

    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed Twiggy Genie SQLite database from real dataset.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=get_settings().DATA_DIR,
        help="Directory containing restaurants.json/csv and dishes.json/csv",
    )
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    try:
        report = seed_database(db, args.data_dir.resolve())
    finally:
        db.close()

    if report["status"] == "missing_files":
        print("DATASET IMPORT STOPPED: Required dataset files are missing.")
        print(f"Searched directory: {report['data_dir']}")
        print("Missing files:")
        for missing in report["missing_files"]:
            print(f"  - {missing}")
        if not report["intents_present"]:
            print("  - (optional for evaluation phase) intents.json")
        print("Please download and extract the challenge dataset into backend/data/ and re-run this script.")
        return 1

    print("=== Twiggy Genie Database Seed Report ===")
    print(f"Data directory: {report['data_dir']}")
    print(f"intents.json retained (not imported): {report['intents_present']}")

    for name in ("restaurants", "dishes"):
        cmp_info = report["comparisons"][name]
        stats = report[name]
        print(f"\n[{name.upper()}]")
        if cmp_info["json_exists"] and cmp_info["csv_exists"]:
            print(
                f"  Format comparison: JSON={cmp_info['json_count']} vs CSV={cmp_info['csv_count']} "
                f"(selected: {cmp_info['selected_format'].upper()})"
            )
        else:
            print(f"  Source format: {cmp_info['selected_format'].upper()}")
        print(f"  Inserted: {stats['inserted']}, Updated: {stats['updated']}, Skipped: {stats['skipped']}")
        print(f"  Verified DB total count: {stats['db_total']}")
        if stats["errors"]:
            print(f"  Errors ({len(stats['errors'])} total, showing first 10):")
            for err in stats["errors"][:10]:
                print(f"    - {err}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
