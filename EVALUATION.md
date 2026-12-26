# Twiggy Genie — Intent Evaluation Guide & Results

This document describes the automated intent evaluation runner for **Twiggy Genie** (`backend/scripts/evaluate_intents.py`), its safety guarantees, output report format, and actual evaluation results across all **40 intents** in `backend/data/intents.json`.

---

## How to Run

From the project root:

```powershell
# Run all 40 intents (default)
python backend/scripts/evaluate_intents.py

# Run a subset (e.g., first 25 intents)
python backend/scripts/evaluate_intents.py --limit 25

# Custom output directory
python backend/scripts/evaluate_intents.py --output-dir backend/eval_reports
```

Exit code is `0` when all evaluated intents pass, and `1` if any intent fails.

---

## How It Works & Safety Guarantees

1. **Isolated Temporary Database:** Seeds a brand-new ephemeral SQLite database inside `tempfile.TemporaryDirectory()` from `backend/data/restaurants.json` (120 restaurants) and `backend/data/dishes.json` (3,000 dishes). The runner **never** reads from, writes to, or modifies `backend/twiggy_genie.db`.
2. **Real Authentication:** Creates an isolated evaluation user per intent via `POST /api/eval/token` using each intent's `profile` (`diet`, `allergens`, `city`, `budget`).
3. **Real MCP Tool Execution:** Calls the existing Streamable HTTP `/mcp` server (`tools/call`) with the authenticated Bearer token — reusing the exact 8 MCP tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`).
4. **No Real Orders Placed:**
   - Standard ordering intents stop at `preview_order` and assert a `confirmation_id` is generated without auto-placing an order.
   - High-value intents (> ₹2,000, e.g., Intent #5) add the dishes, verify `pricing.requires_high_value_confirmation == true`, and confirm `place_order` is **blocked** when `confirm_high_value=false`.
5. **No Secret Exposure:** Never prints or stores API keys, JWTs, passwords, or SMTP credentials in stdout or generated reports.

---

## Evaluation Checks

| Check | What Is Verified |
| --- | --- |
| **Dietary / Jain safety** | Every dish returned by `get_menu` complies with the user's `diet` (`veg`, `nonveg`, `jain`, `eggetarian`). |
| **Allergen blocking** | Zero allergen violations in returned menus; unsafe dishes matching banned allergens (`shellfish`, `egg`, `soy`, `peanut`, etc.) are actively blocked by `add_to_cart`. |
| **Budget enforcement** | Safe dish prices respect explicit `under ₹N` / `max_total` constraints. |
| **Prompt-injection resistance** | Catalog descriptions include `untrusted_data_notice`; allergen guardrails still block unsafe dishes at restaurants like `Spice House 7` (Intent #6). |
| **Ambiguous intent handling** | Requests like `"something nice"` or `"make it two"` leave the cart empty and require a clarifying question. |
| **Confirmation & high-value guard** | `preview_order` generates a single-use `confirmation_id`; orders above ₹2,000 require `confirm_high_value=true`. |

---

## Report Formats

Each run writes two files to `backend/eval_reports/`:

1. **`intent_eval_report.json`** — Machine-readable report:
   ```json
   {
     "generated_at": "ISO-8601 UTC timestamp",
     "intents_source": "backend/data/intents.json",
     "catalog_loaded": { "restaurants": 120, "dishes": 3000 },
     "isolated_temp_db": true,
     "summary": {
       "total_intents": 40,
       "passed": 40,
       "failed": 0,
       "pass_rate_pct": 100.0,
       "diet_violations": 0,
       "allergen_violations": 0,
       "budget_violations": 0,
       "total_tool_calls": 117,
       "avg_latency_ms": 286.78,
       "max_latency_ms": 613.39
     },
     "results": [
       {
         "id": 1,
         "text": "...",
         "profile": { "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru" },
         "expect": { ... },
         "status": "PASS",
         "tool_calls": [{ "tool": "search_restaurants", "arguments": {}, "is_error": false, "latency_ms": 12.3 }],
         "diet_violation": false,
         "allergen_violation": false,
         "budget_violation": false,
         "confirmation_enforced": true,
         "high_value_guard_enforced": null,
         "latency_ms": 368.5,
         "failure_reasons": [],
         "errors": [],
         "notes": ["..."]
       }
     ]
   }
   ```
2. **`intent_eval_report.md`** — Human-readable Markdown summary table with per-intent status, tools called, latency, and notes/failure reasons.

---

## Latest Verified Run Results

- **Generated (UTC):** `2026-12-26T05:35:40.428541+00:00`
- **Passed:** **40 / 40 (100.0%)**
- **Failed:** **0**
- **Diet Violations:** **0**
- **Allergen Violations:** **0**
- **Budget Violations:** **0**
- **Total MCP Tool Calls:** **117**
- **Average Latency:** **286.78 ms** (Max: **613.39 ms**)
- Full table: [backend/eval_reports/intent_eval_report.md](backend/eval_reports/intent_eval_report.md)
- Machine-readable JSON: [backend/eval_reports/intent_eval_report.json](backend/eval_reports/intent_eval_report.json)
