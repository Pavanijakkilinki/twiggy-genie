# Twiggy Genie — AI Food Ordering Platform Backend

Backend API foundation and commerce engine for **Twiggy Genie**, built for the **AI Open Round 2 – AI Engineer Build Challenge**.

> **Current Phase Status:** Phase 1 (FastAPI backend + SQLite with **120 restaurants & 3,000 dishes**), Phase 2 (Authenticated Streamable HTTP **MCP Server at `/mcp`** exposing the 8 exact tools), and Phase 3 (**React + TypeScript + Vite + Tailwind CSS Frontend** + **AI Genie Groq-to-MCP orchestration**) are implemented.

---

## Key Features Implemented

- **FastAPI + SQLAlchemy 2.0 + SQLite** backend with clean layered architecture (`models/`, `schemas/`, `services/`, `routes/`, `utils/`).
- **Idempotent dataset importer** (`backend/scripts/seed_database.py`) that preserves original IDs (`R001`–`R120`, `D0001`–`D3000`), compares JSON vs CSV counts, selects a single source format, validates `restaurant_id` foreign keys, skips/reports invalid rows without inventing data, and leaves `intents.json` untouched for evaluation.
- **JWT Authentication & Profile Management** using `PyJWT` and `bcrypt` password hashing (registration, login, profile retrieval/update, delivery address management).
- **Mandatory Evaluation Token Endpoint** (`POST /api/eval/token`) that creates a fresh, isolated user per request with stored diet, allergens, city, and budget preferences.
- **Restaurant & Dish Commerce APIs** with filtering, menu retrieval, and transparent Haversine-based ETA estimation (no fake live traffic API).
- **User-Isolated Cart & Order Lifecycle** (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, plus cancellation rules and a controlled status simulator).
- **Single-Use Expiring Order Confirmation** (`preview_order` → `confirmation_id` bound to user + cart hash + TTL + invalidated on cart change).
- **AI Genie Chat Orchestration** (`POST /api/chat` + `GET /api/chat/status`) powered by **Groq** (`groq` SDK) driving the real **MCP Streamable HTTP client** (`ClientSession`) across all 8 exact MCP tools.
- **Modern Responsive Frontend** (`frontend/`) built with **React 18, TypeScript, Vite, Tailwind CSS**, and **Lucide icons** featuring Auth, Dashboard, Restaurant Search, Menu, Cart, Order Preview/Confirmation Modal, Order Tracking Timeline, Profile & Safety Settings, and AI Genie Chat with tool-call traces.
- **Official Python MCP SDK Server (`mcp>=1.10.0`)** mounted at **`/mcp`** using **Streamable HTTP** transport, reusing all existing backend services with strict Bearer JWT auth and exposing exactly 8 food-ordering tools.
- **Code-Level Safety Guardrails** enforced in backend services and MCP tools across search, menu, cart add/update, order preview, and order placement:
  - Diet restrictions (`veg`, `nonveg`, `jain`, `eggetarian`)
  - Strict allergen exclusion
  - Closed-restaurant & unavailable-dish blocking
  - High-value order (> ₹2,000) additional confirmation requirement
  - Untrusted catalog text sanitization & prompt-injection flagging

---

## Technologies Used

- Python 3.11+
- FastAPI & Uvicorn
- SQLite & SQLAlchemy 2.0 ORM
- Pydantic v2 & `pydantic-settings`
- `PyJWT` (JWT bearer auth)
- `bcrypt` (password hashing)
- `python-dotenv`
- `pytest` & `httpx` (automated testing)

---

## Folder Structure

```text
open ai/
├── backend/
│   ├── app/
│   │   ├── main.py                  # FastAPI app entrypoint & error handlers
│   │   ├── config.py                # Typed environment configuration
│   │   ├── database.py              # SQLAlchemy engine, session, Base, FK pragma
│   │   ├── models/                  # ORM tables (users, restaurants, dishes, carts, orders, confirmations)
│   │   ├── schemas/                 # Pydantic request/response schemas
│   │   ├── routes/                  # API routers (auth, users, eval, restaurants, dishes, cart, orders, health)
│   │   ├── mcp/                     # Official MCP SDK Streamable HTTP server (/mcp)
│   │   │   ├── __init__.py
│   │   │   ├── auth.py              # ASGI Bearer JWT auth middleware for /mcp
│   │   │   ├── helpers.py           # Shared DB session, user context & error helpers
│   │   │   └── server.py            # FastMCP instance & exact 8 tools
│   │   ├── services/                # Business logic (reused by REST API & MCP tools)
│   │   └── utils/                   # Security, Haversine geo, sanitization, exceptions
│   ├── data/                        # Place extracted challenge dataset files here
│   ├── scripts/
│   │   └── seed_database.py         # Idempotent dataset importer & verifier
│   ├── tests/                       # Pytest test suite (isolated temp DB)
│   ├── .env.example
│   ├── pytest.ini
│   └── requirements.txt
├── .gitignore
├── ARCHITECTURE.md
└── README.md
```

---

## Setup & Installation

### 1. Create and activate a virtual environment (recommended)

On Windows PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment variables

```powershell
Copy-Item .env.example .env
```

Edit `backend/.env` and replace `JWT_SECRET_KEY` with a strong random secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

---

## Dataset Placement & Import

1. Download and extract the official challenge dataset files into `backend/data/`:
   - `restaurants.json` (and/or `restaurants.csv`)
   - `dishes.json` (and/or `dishes.csv`)
   - `intents.json` (retained for evaluation phase — never imported into DB)
   - Dataset `README.md` (if included)
2. Run the idempotent seed script from `backend/`:

```powershell
python -m scripts.seed_database
```

The script prints format comparisons (JSON vs CSV if both exist), inserted/updated/skipped counts, any validation errors, and verified SQLite row totals.

---

## Running the Backend Server

From `backend/`:

```powershell
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- **Swagger UI (Interactive Docs):** `http://127.0.0.1:8000/docs`
- **ReDoc:** `http://127.0.0.1:8000/redoc`
- **Health Check:** `http://127.0.0.1:8000/health`
- **MCP Endpoint (Streamable HTTP):** `http://127.0.0.1:8000/mcp`

---

## MCP Server (Phase 2)

The MCP server runs directly inside the FastAPI app using the **official Python MCP SDK (`FastMCP`)** over **Streamable HTTP** (`stateless_http=True`, `json_response=True`).

- **Endpoint:** `http://127.0.0.1:8000/mcp`
- **Authentication:** Every request MUST include `Authorization: Bearer <jwt>` obtained from `POST /api/auth/register`, `POST /api/auth/login`, or `POST /api/eval/token`. Missing, invalid, or expired tokens return HTTP `401`.
- **Installation:** Included in `backend/requirements.txt` (`mcp>=1.10.0,<2.0.0`). Install with `pip install -r requirements.txt`.

### Available MCP Tools (Exact 8 Tools)

| Tool Name | Required Params | Optional Params | Description |
| --- | --- | --- | --- |
| `search_restaurants` | — | `city`, `cuisine`, `veg_preference`, `budget`, `min_rating`, `max_eta_minutes`, `only_open`, `limit` | Search restaurants safe for user diet/allergens with ETA & untrusted-data notice |
| `get_menu` | `restaurant_id` | — | Get restaurant details & safety-filtered available menu |
| `add_to_cart` | `dish_id` | `quantity` (default `1`) | Validate & add dish to cart (invalidates prior confirmations) |
| `view_cart` | — | — | View user's cart with itemized pricing breakdown |
| `preview_order` | — | `delivery_address`, `delivery_city`, `delivery_lat`, `delivery_lng` | Generate preview, ETA, high-value warning, and single-use `confirmation_id` |
| `place_order` | `confirmation_id` | `confirm_high_value` (default `false`) | Place order strictly via valid confirmation ID (> ₹2,000 requires `confirm_high_value=true`) |
| `track_order` | `order_id` | — | Track status & delivery details for user's own order |
| `cancel_order` | `order_id` | `reason` | Cancel user's order in `PLACED` or `ACCEPTED` status |

### Connect Using MCP Inspector

1. Start the backend server:
   ```powershell
   cd backend
   uvicorn app.main:app --host 127.0.0.1 --port 8000
   ```
2. Generate an evaluation Bearer token:
   ```powershell
   Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/eval/token" `
     -ContentType "application/json" `
     -Body '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
   ```
3. Launch MCP Inspector:
   ```powershell
   npx @modelcontextprotocol/inspector
   ```
4. In Inspector UI:
   - **Transport Type:** `Streamable HTTP`
   - **URL:** `http://127.0.0.1:8000/mcp`
   - **Authentication / Custom Header:** `Authorization: Bearer <YOUR_TOKEN>`
   - Click **Connect**, then inspect **Tools** (`List Tools` shows all 8 tools).

### Example Streamable HTTP JSON-RPC Call

```powershell
curl.exe -X POST "http://127.0.0.1:8000/mcp" `
  -H "Authorization: Bearer <YOUR_TOKEN>" `
  -H "Content-Type: application/json" `
  -H "Accept: application/json, text/event-stream" `
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"get_menu","arguments":{"restaurant_id":"R001"}}}'
```

---

### Frontend Setup & Run (Phase 3)

1. From a **second terminal**, install frontend dependencies and start Vite:

```powershell
cd frontend
npm install
npm run dev
```

2. Open **`http://localhost:5173`** in your browser. Vite proxies `/api`, `/health`, and `/mcp` directly to `http://127.0.0.1:8000`.
3. Production build check:

```powershell
cd frontend
npm run build
```

### AI Genie (Groq) Configuration

Add your Groq API key to `backend/.env` (never put API keys in `frontend/`!):

```env
GROQ_API_KEY=your_real_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
GROQ_MAX_TOOL_ITERATIONS=8
GROQ_TEMPERATURE=0.2
MCP_SERVER_URL=http://127.0.0.1:8000/mcp
```

Restart the backend server after updating `backend/.env`.

---

## Running Automated Tests

From `backend/`:

```powershell
pytest
```

All tests run against an isolated temporary SQLite database created per test function; they never modify `backend/data/` or `twiggy_genie.db`.

---

## Intent Evaluation Runner (All 40 Intents)

To run the automated evaluation suite across all 40 intents in `backend/data/intents.json` using the real `POST /api/eval/token` endpoint and Streamable HTTP `/mcp` tools:

```powershell
# Run all 40 intents (isolated temporary SQLite DB; real DB untouched)
python backend/scripts/evaluate_intents.py

# Or run the first 25 intents
python backend/scripts/evaluate_intents.py --limit 25
```

This generates:
- `backend/eval_reports/intent_eval_report.json` (machine-readable report)
- `backend/eval_reports/intent_eval_report.md` (human-readable Markdown report)

See [EVALUATION.md](EVALUATION.md) for the report format, safety guarantees, and latest results.

---

## API Endpoints Summary

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/` | No | Service metadata and links |
| `GET` | `/health` | No | Server, DB connectivity, and catalog counts |
| `POST` | `/api/auth/register` | No | Register a user account and receive JWT |
| `POST` | `/api/auth/login` | No | Login with email/password and receive JWT |
| `POST` | `/api/eval/token` | No | Create fresh isolated eval user and return `{ "token": "..." }` |
| `GET` | `/api/users/me` | Bearer | Get authenticated user profile |
| `PUT` / `PATCH` | `/api/users/me` | Bearer | Update user profile & dietary/allergen preferences |
| `PUT` | `/api/users/me/address` | Bearer | Update delivery address and coordinates |
| `GET` | `/api/restaurants` | Optional | Search restaurants by city, cuisine, name, rating, price band, open status |
| `GET` | `/api/restaurants/{id}` | Optional | Get restaurant details (with untrusted-text metadata) |
| `GET` | `/api/restaurants/{id}/menu` | Optional | Get restaurant menu (safety-filtered when authenticated) |
| `GET` | `/api/restaurants/{id}/eta` | Optional | Calculate Haversine-based ETA estimate |
| `GET` | `/api/dishes` | Optional | Search dishes (safety-filtered when authenticated) |
| `GET` | `/api/dishes/{id}` | Optional | Get dish details with per-user safety flags |
| `GET` | `/api/cart` | Bearer | View cart items and pricing breakdown |
| `POST` | `/api/cart/items` | Bearer | Add dish to cart (safety & open-restaurant checked) |
| `PUT` / `PATCH` | `/api/cart/items/{item_id}` | Bearer | Update cart item quantity |
| `DELETE` | `/api/cart/items/{item_id}` | Bearer | Remove item from cart |
| `DELETE` | `/api/cart` | Bearer | Clear cart |
| `POST` | `/api/orders/preview` | Bearer | Generate order preview & single-use expiring `confirmation_id` |
| `POST` | `/api/orders` | Bearer | Place order using valid `confirmation_id` (and `confirm_high_value` if > ₹2,000) |
| `GET` | `/api/orders` | Bearer | View authenticated user's order history |
| `GET` | `/api/orders/{order_id}` | Bearer | Track a specific user order |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer | Cancel order in `PLACED` or `ACCEPTED` status |
| `POST` | `/api/orders/{order_id}/advance-status` | Bearer | Controlled status simulator forward transition |
| `GET` | `/api/chat/status` | No | Check if AI Genie / Groq key is configured (never exposes key) |
| `POST` | `/api/chat` | Bearer | Send message to AI Genie (Groq → MCP Client → 8 MCP tools) |

---

## Known Limitations

- **ETA model:** Uses Haversine straight-line distance × road factor (1.3) ÷ assumed speed (22 km/h) + handover buffer (5 min). No live traffic API is integrated.
- **Single-restaurant cart:** Users can order from one restaurant per cart (standard food-delivery behavior).
- **MCP Inspector:** Uses `npx @modelcontextprotocol/inspector` (requires Node.js on your machine to open the visual UI).
- **Groq API key required for live chat:** `POST /api/chat` returns HTTP 503 (`AI_NOT_CONFIGURED`) until you place a valid `GROQ_API_KEY` in `backend/.env`.
- **Cart removal/decrement in AI chat:** Because the MCP server strictly keeps the 8 specified tools (which include `add_to_cart`, not remove/update), decreasing quantity or removing items is performed on the Shopping Cart UI page.

---

## Safe Testing & Evaluator Login Instructions

No real passwords, API keys, or default production admin credentials are committed in this repository. Evaluators can safely test every role:

- **Customer account:** Open `/auth` and click **Create Account** (or call `POST /api/auth/register`), or generate an isolated evaluation user via `POST /api/eval/token` with `{ "diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500 }`.
- **Restaurant Owner Portal (`/owner/login`):** Select **City → Restaurant → First Time Registration**, enter a personal email and self-created password, verify the 6-digit OTP (delivered via Brevo HTTPS API or Gmail SMTP), and approve the request from the Admin Dashboard.
- **Admin Dashboard (`/admin/login`):** Configure `ADMIN_EMAIL` and `ADMIN_PASSWORD` in `backend/.env` (or your host's environment variables); no Admin credentials are hardcoded.

---

## Feature Implementation Status

| Feature Area | Status | Notes |
| --- | --- | --- |
| FastAPI backend, SQLite & catalog seeding (`R001`–`R120`, `D0001`–`D3000`) | **Implemented** | Idempotent via `backend/scripts/seed_database.py` |
| Auth, JWT, user profiles & `POST /api/eval/token` | **Implemented** | `bcrypt` password hashing + isolated eval users |
| MCP Streamable HTTP server (`/mcp`, exact 8 tools) | **Implemented** | Bearer JWT gate + DNS rebinding protection |
| Guardrails (diet, Jain, allergens, closed restaurant, > ₹2,000 confirm, prompt injection) | **Implemented** | Enforced in backend services & MCP tools |
| React + TypeScript + Vite + Tailwind frontend & SPA serving | **Implemented** | Served from FastAPI in single-service Docker/Railway build |
| AI Genie chat, persistent history & multilingual (`en`, `te`, `hi`, `auto`) | **Implemented** | Groq primary + optional Gemini fallback |
| Voice input (Groq Whisper STT) & response playback (Web Speech TTS) | **Implemented** | Editable transcript before sending |
| Restaurant Owner Portal, Email OTP, Permanent Email Lock & Admin Dashboard | **Implemented** | Supports Brevo HTTPS API (cloud) & Gmail SMTP (local) |
| Intent evaluation runner (`backend/scripts/evaluate_intents.py`) | **Implemented** | Runs all 40 intents in `backend/data/intents.json` against isolated temp DB (`40/40` passing) |
| Live traffic / GPS delivery tracking | **Pending / Simulated** | Uses deterministic Haversine ETA & controlled status lifecycle |
| Real payment gateway & SMS/push notifications | **Pending** | Out of scope for this challenge build |

---

## AI Usage Log

| Component | Provider / Model | Purpose | Guardrails |
| --- | --- | --- | --- |
| AI Genie Chat (primary) | Groq (`openai/gpt-oss-120b`, fallback `openai/gpt-oss-20b`) | Understands natural-language English/Telugu/Hindi food-ordering requests and invokes the 8 MCP tools | Zero direct DB writes; all actions go through `/mcp` + code-level safety checks; untrusted catalog text notice |
| AI Genie Chat (optional external fallback) | OpenAI-compatible API (e.g., Google Gemini `gemini-3.5-flash-lite`) | Automatic failover on HTTP 429 / 5xx / timeout without asking the user to retry | Same conversation context, system prompt, and turn-level idempotency ledger |
| Speech-to-Text (voice input) | Groq Whisper (`whisper-large-v3`) via `POST /api/voice/transcribe` | Transcribes Telugu, Hindi, and Indian English audio into the editable chat composer | Never auto-sends; audio is processed in memory and not saved to disk |
| Text-to-Speech (voice output) | Browser Web Speech Synthesis API | Optional client-side playback of AI chat replies | Text always remains visible alongside audio controls |
