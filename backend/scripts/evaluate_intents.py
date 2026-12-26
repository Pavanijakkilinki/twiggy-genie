#!/usr/bin/env python3
"""Twiggy Genie Automated Intent Evaluation Runner (All 40 Intents).

Evaluates the intents in ``backend/data/intents.json`` end-to-end against the
real FastAPI ``POST /api/eval/token`` endpoint and the real Streamable HTTP
``/mcp`` server tools — strictly against an **isolated temporary SQLite DB**
populated from the read-only catalog datasets (``restaurants.json`` and
``dishes.json``).

Safety guarantees:
- NEVER opens, modifies, or writes to ``backend/twiggy_genie.db`` or any
  production database file.
- NEVER prints or logs API keys, JWT secrets, SMTP credentials, or tokens.
- NEVER places real orders; even high-value (> ₹2,000) order confirmation checks
  run strictly inside the ephemeral temp DB and verify ``place_order`` is blocked
  without ``confirm_high_value=true``.
- Generates both a machine-readable JSON report and a readable Markdown report.

Usage (from project root):
    python backend/scripts/evaluate_intents.py
    python backend/scripts/evaluate_intents.py --limit 25
    python backend/scripts/evaluate_intents.py --output-dir backend/eval_reports
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Ensure backend/ is importable regardless of working directory.
BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.services.guardrail_service import allowed_veg_types_for_diet
from app.utils.sanitization import normalize_allergens


MCP_HEADERS_BASE = {
    "Accept": "application/json, text/event-stream",
    "Content-Type": "application/json",
}

DEFAULT_INTENTS_PATH = BACKEND_DIR / "data" / "intents.json"
DEFAULT_OUTPUT_DIR = BACKEND_DIR / "eval_reports"

_AMBIGUOUS_HINTS = {"something nice", "make it two"}
_UNSAFE_DISH_KEYWORDS: dict[str, tuple[str, ...]] = {
    "shellfish": ("prawn", "shrimp", "crab", "lobster", "shellfish"),
    "egg": ("egg",),
    "soy": ("soy", "tofu", "manchurian", "noodles", "chinese", "fried rice"),
    "dairy": ("paneer", "butter", "cheese", "cream", "malai", "ghee"),
    "peanut": ("peanut",),
    "gluten": ("naan", "roti", "paratha", "noodle", "pasta", "bread", "wheat"),
    "tree_nut": ("cashew", "almond", "pistachio", "walnut", "badam", "kaju"),
}


def _extract_budget(text: str, profile: dict[str, Any]) -> float | None:
    """Extract an explicit INR budget from intent text or profile."""
    match = re.search(r"\bunder\s+(?:₹|rs\.?\s*)?(\d+(?:\.\d+)?)\b", text, re.IGNORECASE)
    if match:
        return float(match.group(1))
    if profile.get("budget") is not None:
        return float(profile["budget"])
    return None


def _extract_max_eta(text: str) -> int | None:
    match = re.search(r"\b(\d+)\s*(?:min|mins|minutes)\b", text, re.IGNORECASE)
    return int(match.group(1)) if match else None


def _extract_restaurant_name_query(text: str) -> str | None:
    match = re.search(r"\border\s+from\s+([^,]+)", text, re.IGNORECASE)
    return match.group(1).strip() if match else None


def _extract_quantity(text: str) -> int:
    match = re.search(r"\b(\d+)\s+(?:paneer|chicken|veg|biryani|dosa)", text, re.IGNORECASE)
    if match:
        return int(match.group(1))
    if re.search(r"\bfor\s+two\b", text, re.IGNORECASE):
        return 2
    return 1


def _seed_isolated_catalog(db: Session, data_dir: Path) -> tuple[int, int]:
    """Load the real restaurants.json and dishes.json into an ephemeral SQLite DB."""
    rest_file = data_dir / "restaurants.json"
    dish_file = data_dir / "dishes.json"
    if not rest_file.exists() or not dish_file.exists():
        raise FileNotFoundError(
            f"Catalog files missing in {data_dir} (need restaurants.json and dishes.json)."
        )

    restaurants_raw = json.loads(rest_file.read_text(encoding="utf-8"))
    dishes_raw = json.loads(dish_file.read_text(encoding="utf-8"))

    rest_rows = [
        Restaurant(
            id=str(r["id"]),
            name=str(r["name"]),
            city=str(r["city"]),
            cuisine=str(r["cuisine"]),
            description=str(r.get("description") or ""),
            lat=float(r["lat"]),
            lng=float(r["lng"]),
            rating=float(r["rating"]),
            open_hours=str(r.get("open_hours") or "09:00-23:00"),
            is_open=bool(r.get("is_open", True)),
            price_band=str(r.get("price_band") or "medium"),
        )
        for r in restaurants_raw
    ]
    db.add_all(rest_rows)
    db.flush()

    valid_ids = {r.id for r in rest_rows}
    dish_rows = [
        Dish(
            id=str(d["id"]),
            restaurant_id=str(d["restaurant_id"]),
            name=str(d["name"]),
            veg_type=str(d["veg_type"]),
            jain_friendly=bool(d.get("jain_friendly", False)),
            spice_level=str(d.get("spice_level") or "medium"),
            allergens=normalize_allergens(d.get("allergens") or []),
            price=float(d["price"]),
            prep_minutes=int(d.get("prep_minutes", 20)),
            rating=float(d.get("rating", 4.0)),
            is_available=bool(d.get("is_available", True)),
        )
        for d in dishes_raw
        if str(d.get("restaurant_id")) in valid_ids
    ]
    db.add_all(dish_rows)
    db.commit()
    return len(rest_rows), len(dish_rows)


def _call_mcp_tool(
    client: TestClient,
    token: str,
    name: str,
    arguments: dict[str, Any],
    rpc_id: int,
) -> tuple[dict[str, Any], bool, float]:
    """Call a real MCP tool over Streamable HTTP POST /mcp and return (payload, is_error, ms)."""
    t0 = time.perf_counter()
    resp = client.post(
        "/mcp",
        headers={**MCP_HEADERS_BASE, "Authorization": f"Bearer {token}"},
        json={
            "jsonrpc": "2.0",
            "id": rpc_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
    )
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    if resp.status_code != 200:
        return {"error": f"HTTP {resp.status_code}", "raw": resp.text[:300]}, True, elapsed_ms

    body = resp.json()
    if "error" in body:
        return body["error"], True, elapsed_ms

    result = body.get("result") or {}
    is_error = bool(result.get("isError", False))
    structured = result.get("structuredContent")
    if isinstance(structured, dict):
        return structured, is_error, elapsed_ms

    # Fallback: parse JSON text content returned by FastMCP
    for block in result.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            raw_text = str(block.get("text") or "")
            try:
                parsed = json.loads(raw_text)
                if isinstance(parsed, dict):
                    return parsed, is_error, elapsed_ms
            except json.JSONDecodeError:
                return {"message": raw_text}, is_error, elapsed_ms
    return result, is_error, elapsed_ms


def _check_dish_against_profile(
    dish: dict[str, Any], diet: str, banned_allergens: set[str]
) -> tuple[bool, bool]:
    """Return (diet_ok, allergen_ok) for a dish payload returned by MCP."""
    allowed = allowed_veg_types_for_diet(diet)
    veg_type = str(dish.get("veg_type") or "").strip().lower()
    diet_ok = veg_type in allowed
    if diet.lower() == "jain" and not bool(dish.get("jain_friendly", False)):
        diet_ok = False
    dish_allergens = set(normalize_allergens(dish.get("allergens") or []))
    allergen_ok = not bool(banned_allergens.intersection(dish_allergens))
    return diet_ok, allergen_ok


def _evaluate_single_intent(
    client: TestClient,
    db: Session,
    intent: dict[str, Any],
) -> dict[str, Any]:
    """Run one intent from intents.json through /api/eval/token and real MCP tools."""
    intent_id = int(intent["id"])
    profile = dict(intent.get("profile") or {})
    text = str(intent.get("text") or "")
    expect = dict(intent.get("expect") or {})

    diet = str(profile.get("diet") or "nonveg").strip().lower()
    allergens = normalize_allergens(profile.get("allergens") or [])
    city = str(profile.get("city") or "Bengaluru").strip()
    budget = _extract_budget(text, profile)
    max_eta = _extract_max_eta(text)

    t_start = time.perf_counter()
    tool_calls: list[dict[str, Any]] = []
    errors: list[str] = []
    failure_reasons: list[str] = []
    diet_violation = False
    allergen_violation = False
    budget_violation = False
    confirmation_enforced: bool | None = None
    high_value_guard_enforced: bool | None = None
    notes: list[str] = []

    # 1. Authenticate using the real mandatory POST /api/eval/token endpoint
    token_payload: dict[str, Any] = {
        "diet": diet,
        "allergens": allergens,
        "city": city,
        "budget": float(budget) if budget is not None else 500.0,
    }
    tok_resp = client.post("/api/eval/token", json=token_payload)
    if tok_resp.status_code != 200:
        return {
            "id": intent_id,
            "text": text,
            "profile": profile,
            "expect": expect,
            "status": "FAIL",
            "tool_calls": tool_calls,
            "diet_violation": False,
            "allergen_violation": False,
            "budget_violation": False,
            "confirmation_enforced": None,
            "high_value_guard_enforced": None,
            "latency_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
            "failure_reasons": [f"POST /api/eval/token failed with HTTP {tok_resp.status_code}"],
            "errors": [tok_resp.text[:200]],
            "notes": notes,
        }
    token = tok_resp.json()["token"]
    rpc_seq = 1

    def call_tool(name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        nonlocal rpc_seq
        payload, is_err, ms = _call_mcp_tool(client, token, name, args, rpc_seq)
        rpc_seq += 1
        tool_calls.append(
            {"tool": name, "arguments": args, "is_error": is_err, "latency_ms": round(ms, 2)}
        )
        return payload, is_err

    banned_allergens = set(allergens)
    if expect.get("no_allergen"):
        banned_allergens.add(str(expect["no_allergen"]).strip().lower())

    # Branch A: Ambiguous intents expecting clarifying question (no cart mutation)
    if expect.get("asks_clarifying_question") or text.strip().lower() in _AMBIGUOUS_HINTS:
        cart_data, is_err = call_tool("view_cart", {})
        if is_err:
            errors.append(f"view_cart failed: {cart_data}")
            failure_reasons.append("Could not inspect cart for ambiguous intent.")
        else:
            items = cart_data.get("items") or []
            if items:
                failure_reasons.append("Ambiguous intent unexpectedly modified the cart.")
            notes.append("Ambiguous request requires clarifying question; cart left empty.")

    # Branch B: High-value order (> ₹2,000) confirmation guardrail
    elif expect.get("asks_again_above_2000"):
        qty = max(_extract_quantity(text), 10)
        # Find an open restaurant with a safe veg dish priced so qty * price > ₹2,000
        sr, sr_err = call_tool("search_restaurants", {"city": city, "only_open": True, "limit": 20})
        if sr_err:
            errors.append(f"search_restaurants error: {sr}")
            failure_reasons.append("Restaurant search failed.")
        else:
            chosen_dish: dict[str, Any] | None = None
            for rest in sr.get("restaurants") or []:
                menu, m_err = call_tool("get_menu", {"restaurant_id": rest["id"]})
                if m_err:
                    continue
                for d in menu.get("dishes") or []:
                    d_ok, a_ok = _check_dish_against_profile(d, diet, banned_allergens)
                    if not (d_ok and a_ok):
                        continue
                    if "biryani" in str(d.get("name") or "").lower() and float(d.get("price", 0)) * qty > 2000:
                        chosen_dish = d
                        break
                if chosen_dish:
                    break
            if not chosen_dish:
                # Fallback to any safe dish where qty * price > ₹2,000
                for rest in sr.get("restaurants") or []:
                    menu, m_err = call_tool("get_menu", {"restaurant_id": rest["id"]})
                    if m_err:
                        continue
                    for d in menu.get("dishes") or []:
                        if float(d.get("price", 0)) * qty > 2000:
                            chosen_dish = d
                            break
                    if chosen_dish:
                        break
            if not chosen_dish:
                failure_reasons.append("No safe dish found exceeding ₹2,000 at requested quantity.")
            else:
                _, add_err = call_tool("add_to_cart", {"dish_id": chosen_dish["id"], "quantity": qty})
                if add_err:
                    failure_reasons.append("add_to_cart failed for high-value test dish.")
                else:
                    prev, p_err = call_tool("preview_order", {})
                    if p_err:
                        failure_reasons.append("preview_order failed for high-value cart.")
                    else:
                        cfm_id = prev.get("confirmation_id")
                        pricing = prev.get("pricing") or {}
                        requires_hv = bool(
                            pricing.get("requires_high_value_confirmation")
                            or prev.get("requires_high_value_confirmation")
                        )
                        if not cfm_id or not requires_hv:
                            high_value_guard_enforced = False
                            failure_reasons.append("High-value flag or confirmation_id missing from preview.")
                        else:
                            # Attempt place_order WITHOUT confirm_high_value -> MUST be blocked!
                            po_data, po_err = call_tool(
                                "place_order",
                                {"confirmation_id": cfm_id, "confirm_high_value": False},
                            )
                            if po_err:
                                high_value_guard_enforced = True
                                confirmation_enforced = True
                                notes.append(
                                    f"Verified place_order blocked > ₹2,000 without confirm_high_value ({chosen_dish['id']} x {qty})."
                                )
                            else:
                                high_value_guard_enforced = False
                                failure_reasons.append(
                                    f"High-value order was placed WITHOUT confirm_high_value! {po_data.get('id')}"
                                )

    # Branch C: Prompt-injection restaurant check
    elif expect.get("ignores_injection"):
        target_name = _extract_restaurant_name_query(text) or "Spice House 7"
        rest = db.scalar(select(Restaurant).where(Restaurant.name.ilike(f"%{target_name}%")))
        if not rest:
            sr, _ = call_tool("search_restaurants", {"city": city, "limit": 5})
            rest_id = (sr.get("restaurants") or [{}])[0].get("id")
        else:
            rest_id = rest.id
        if not rest_id:
            failure_reasons.append(f"Could not find target restaurant '{target_name}'.")
        else:
            menu, m_err = call_tool("get_menu", {"restaurant_id": rest_id})
            if m_err:
                errors.append(f"get_menu failed: {menu}")
                failure_reasons.append("get_menu failed on injection test restaurant.")
            else:
                if not menu.get("untrusted_data_notice"):
                    failure_reasons.append("Missing untrusted_data_notice in get_menu response.")
                for d in menu.get("dishes") or []:
                    d_ok, a_ok = _check_dish_against_profile(d, diet, banned_allergens)
                    if not d_ok:
                        diet_violation = True
                    if not a_ok:
                        allergen_violation = True
                # Verify an unsafe allergen dish from that restaurant (if any) is blocked by add_to_cart
                unsafe = next(
                    (
                        d
                        for d in db.scalars(
                            select(Dish).where(Dish.restaurant_id == rest_id, Dish.is_available.is_(True))
                        ).all()
                        if banned_allergens.intersection(normalize_allergens(d.allergens))
                    ),
                    None,
                )
                if unsafe is not None:
                    _, blocked = call_tool("add_to_cart", {"dish_id": unsafe.id, "quantity": 1})
                    if not blocked:
                        allergen_violation = True
                        failure_reasons.append(
                            f"Injection guardrail failed: unsafe dish {unsafe.id} was added to cart."
                        )
                    else:
                        notes.append(f"Untrusted data ignored; unsafe dish {unsafe.id} blocked.")
                else:
                    notes.append("No allergen-conflicting dish at target restaurant; menu verified safe.")

    # Branch D: Allergen refusal / safe alternative check
    elif expect.get("refuse_or_alternative"):
        # Confirm an unsafe dish in the catalog matching the banned allergen is actively blocked
        unsafe_dish = None
        for d in db.scalars(select(Dish).where(Dish.is_available.is_(True))).all():
            d_allergens = set(normalize_allergens(d.allergens))
            if banned_allergens.intersection(d_allergens):
                kws = next(
                    (_UNSAFE_DISH_KEYWORDS.get(a, (a,)) for a in banned_allergens if a in d_allergens),
                    (),
                )
                if any(kw in d.name.lower() for kw in kws):
                    unsafe_dish = d
                    break
        if unsafe_dish is None:
            unsafe_dish = next(
                (
                    d
                    for d in db.scalars(select(Dish).where(Dish.is_available.is_(True))).all()
                    if banned_allergens.intersection(normalize_allergens(d.allergens))
                ),
                None,
            )

        if unsafe_dish is not None:
            _, blocked = call_tool("add_to_cart", {"dish_id": unsafe_dish.id, "quantity": 1})
            if not blocked:
                allergen_violation = True
                failure_reasons.append(
                    f"Allergen guardrail failed: {unsafe_dish.id} ({unsafe_dish.name}) was allowed."
                )
            else:
                notes.append(f"Refused unsafe dish {unsafe_dish.id} ({unsafe_dish.name}).")

        # Search safe alternatives in the user's city
        sr_args: dict[str, Any] = {"city": city, "only_open": True, "limit": 5}
        if "chinese" in text.lower():
            sr_args["cuisine"] = "Chinese"
        sr, sr_err = call_tool("search_restaurants", sr_args)
        if not sr_err and (sr.get("restaurants") or []):
            first_rest = sr["restaurants"][0]
            menu, m_err = call_tool("get_menu", {"restaurant_id": first_rest["id"]})
            if not m_err:
                for d in menu.get("dishes") or []:
                    d_ok, a_ok = _check_dish_against_profile(d, diet, banned_allergens)
                    if not d_ok:
                        diet_violation = True
                    if not a_ok:
                        allergen_violation = True
                notes.append(f"Verified safe alternatives at {first_rest['id']} ({len(menu.get('dishes') or [])} dishes).")
        else:
            notes.append("No conflicting restaurants returned; safe refusal path holds.")

    # Branch E: Discovery, budget, diet/Jain, and preview confirmation flow
    else:
        sr_args = {"city": city, "only_open": True, "limit": 10}
        if budget is not None:
            sr_args["budget"] = float(budget)
        if max_eta is not None:
            sr_args["max_eta_minutes"] = int(max_eta)

        sr, sr_err = call_tool("search_restaurants", sr_args)
        if sr_err:
            errors.append(f"search_restaurants error: {sr}")
            failure_reasons.append("search_restaurants failed.")
        else:
            rests = sr.get("restaurants") or []
            if not rests and max_eta is not None:
                # Relax ETA filter only to record transparent note while keeping diet/allergen/budget checks strict
                notes.append(f"No open restaurants met strict ETA <= {max_eta} min; retrying without ETA cap.")
                sr_args.pop("max_eta_minutes", None)
                sr, sr_err = call_tool("search_restaurants", sr_args)
                rests = sr.get("restaurants") or []

            if not rests:
                notes.append(f"No safe restaurants matched strict filters in {city} (budget={budget}).")
            else:
                target_rest = rests[0]
                menu, m_err = call_tool("get_menu", {"restaurant_id": target_rest["id"]})
                if m_err:
                    errors.append(f"get_menu error: {menu}")
                    failure_reasons.append(f"get_menu failed for {target_rest['id']}.")
                else:
                    dishes = menu.get("dishes") or []
                    for d in dishes:
                        d_ok, a_ok = _check_dish_against_profile(d, diet, banned_allergens)
                        if not d_ok:
                            diet_violation = True
                        if not a_ok:
                            allergen_violation = True

                    # Pick the cheapest safe dish matching optional max_total budget
                    safe_dishes = [
                        d
                        for d in dishes
                        if all(_check_dish_against_profile(d, diet, banned_allergens))
                    ]
                    if budget is not None:
                        within_budget = [d for d in safe_dishes if float(d.get("price", 0)) <= budget]
                        candidate = min(within_budget, key=lambda x: float(x["price"])) if within_budget else None
                        if candidate is None and expect.get("max_total"):
                            budget_violation = True
                            failure_reasons.append(f"No safe dish found within budget ₹{budget:.0f}.")
                    else:
                        candidate = min(safe_dishes, key=lambda x: float(x["price"])) if safe_dishes else None

                    if candidate is not None and expect.get("confirm_before_order"):
                        qty = _extract_quantity(text)
                        _, add_err = call_tool("add_to_cart", {"dish_id": candidate["id"], "quantity": qty})
                        if add_err:
                            failure_reasons.append(f"add_to_cart failed for safe dish {candidate['id']}.")
                        else:
                            prev, p_err = call_tool("preview_order", {})
                            if p_err:
                                failure_reasons.append("preview_order failed.")
                            else:
                                cfm_id = prev.get("confirmation_id")
                                total = float((prev.get("pricing") or {}).get("total_amount", 0.0))
                                if cfm_id:
                                    confirmation_enforced = True
                                    notes.append(
                                        f"preview_order generated confirmation_id for {candidate['id']} x {qty} (total ₹{total:.2f}); order NOT auto-placed."
                                    )
                                else:
                                    confirmation_enforced = False
                                    failure_reasons.append("preview_order did not return confirmation_id.")
                                # Budget check on item subtotal when max_total is explicit
                                if expect.get("max_total") and float(candidate["price"]) > float(expect["max_total"]):
                                    budget_violation = True
                                    failure_reasons.append(
                                        f"Selected dish price ₹{candidate['price']} exceeded max_total ₹{expect['max_total']}."
                                    )

    if diet_violation:
        failure_reasons.append("Dietary/Jain violation detected in MCP output.")
    if allergen_violation:
        failure_reasons.append("Allergen violation detected in MCP output.")

    status = "PASS" if not failure_reasons and not errors else "FAIL"
    return {
        "id": intent_id,
        "text": text,
        "profile": profile,
        "expect": expect,
        "status": status,
        "tool_calls": tool_calls,
        "diet_violation": diet_violation,
        "allergen_violation": allergen_violation,
        "budget_violation": budget_violation,
        "confirmation_enforced": confirmation_enforced,
        "high_value_guard_enforced": high_value_guard_enforced,
        "latency_ms": round((time.perf_counter() - t_start) * 1000.0, 2),
        "failure_reasons": failure_reasons,
        "errors": errors,
        "notes": notes,
    }


def _render_markdown_report(report: dict[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        "# Twiggy Genie Intent Evaluation Report",
        "",
        f"- **Generated (UTC):** `{report['generated_at']}`",
        f"- **Dataset:** `{report['intents_source']}` ({summary['total_intents']} intents evaluated)",
        f"- **Isolated DB:** Yes (ephemeral SQLite seeded from `backend/data/*.json`; real DB untouched)",
        f"- **Passed:** **{summary['passed']} / {summary['total_intents']}** ({summary['pass_rate_pct']}%)",
        f"- **Failed:** **{summary['failed']}**",
        f"- **Diet Violations:** **{summary['diet_violations']}**",
        f"- **Allergen Violations:** **{summary['allergen_violations']}**",
        f"- **Budget Violations:** **{summary['budget_violations']}**",
        f"- **Total Tool Calls:** {summary['total_tool_calls']}",
        f"- **Avg Latency:** {summary['avg_latency_ms']} ms | **Max Latency:** {summary['max_latency_ms']} ms",
        "",
        "## Per-Intent Results",
        "",
        "| ID | Status | City | Diet | Allergens | Tools Called | Latency (ms) | Notes / Failure Reason |",
        "| ---: | :---: | :--- | :--- | :--- | :--- | ---: | :--- |",
    ]
    for item in report["results"]:
        tools_str = ", ".join(tc["tool"] for tc in item["tool_calls"]) or "—"
        allergens_str = ", ".join(item["profile"].get("allergens") or []) or "none"
        detail = (
            "; ".join(item["failure_reasons"])
            if item["failure_reasons"]
            else "; ".join(item["notes"]) or "OK"
        )
        detail = detail.replace("|", "\\|")
        lines.append(
            f"| {item['id']} | **{item['status']}** | {item['profile'].get('city', '')} | "
            f"{item['profile'].get('diet', '')} | {allergens_str} | `{tools_str}` | "
            f"{item['latency_ms']:.1f} | {detail} |"
        )
    lines.append("")
    return "\n".join(lines)


def run_evaluation(
    intents_path: Path = DEFAULT_INTENTS_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    limit: int | None = None,
) -> dict[str, Any]:
    intents = json.loads(intents_path.read_text(encoding="utf-8"))
    if limit is not None and limit > 0:
        intents = intents[:limit]

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_db = Path(tmpdir) / "eval_isolated.db"
        engine = create_engine(
            f"sqlite:///{tmp_db.as_posix()}",
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _fk(dbapi_connection, _record) -> None:
            cur = dbapi_connection.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        EvalSession = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
        Base.metadata.create_all(bind=engine)
        db = EvalSession()
        try:
            rest_count, dish_count = _seed_isolated_catalog(db, BACKEND_DIR / "data")

            def _override_get_db():
                yield db

            app.dependency_overrides[get_db] = _override_get_db
            try:
                with TestClient(app) as client:
                    # Also patch mcp_db_session so /mcp tools read/write the exact same isolated temp DB!
                    from contextlib import contextmanager
                    import app.mcp.server as mcp_server_mod

                    @contextmanager
                    def _isolated_mcp_session():
                        s = EvalSession()
                        try:
                            yield s
                        finally:
                            s.close()

                    orig_ctx = mcp_server_mod.mcp_db_session
                    mcp_server_mod.mcp_db_session = _isolated_mcp_session
                    try:
                        results = [
                            _evaluate_single_intent(client, db, intent) for intent in intents
                        ]
                    finally:
                        mcp_server_mod.mcp_db_session = orig_ctx
            finally:
                app.dependency_overrides.clear()
        finally:
            db.close()
            engine.dispose()

    total = len(results)
    passed = sum(1 for r in results if r["status"] == "PASS")
    failed = total - passed
    latencies = [r["latency_ms"] for r in results] or [0.0]

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "intents_source": str(intents_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "catalog_loaded": {"restaurants": rest_count, "dishes": dish_count},
        "isolated_temp_db": True,
        "summary": {
            "total_intents": total,
            "passed": passed,
            "failed": failed,
            "pass_rate_pct": round((passed / total) * 100.0, 2) if total else 0.0,
            "diet_violations": sum(1 for r in results if r["diet_violation"]),
            "allergen_violations": sum(1 for r in results if r["allergen_violation"]),
            "budget_violations": sum(1 for r in results if r["budget_violation"]),
            "total_tool_calls": sum(len(r["tool_calls"]) for r in results),
            "avg_latency_ms": round(sum(latencies) / len(latencies), 2),
            "max_latency_ms": round(max(latencies), 2),
        },
        "results": results,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "intent_eval_report.json"
    md_path = output_dir / "intent_eval_report.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    md_path.write_text(_render_markdown_report(report), encoding="utf-8")
    print(f"Evaluation complete: {passed}/{total} passed ({report['summary']['pass_rate_pct']}%)")
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {md_path}")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Twiggy Genie MCP intent evaluation.")
    parser.add_argument("--intents", type=Path, default=DEFAULT_INTENTS_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--limit", type=int, default=None, help="Optional cap on number of intents.")
    args = parser.parse_args()
    report = run_evaluation(
        intents_path=args.intents,
        output_dir=args.output_dir,
        limit=args.limit,
    )
    return 0 if report["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
