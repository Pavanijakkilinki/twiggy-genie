# Twiggy Genie — Backend Architecture

This document explains the architecture, database schema, security guardrails, and design trade-offs of the **Twiggy Genie** backend.

---

## 1. System Architecture

The backend follows a clean layered architecture so that the **future MCP server** and **future React frontend** can both sit cleanly on top of the exact same business logic and guardrails.

```mermaid
flowchart TD
    RESTClient["REST Client / Swagger / Future React"] --> Routes["FastAPI Routes (app/routes/)"]
    MCPClient["AI Assistant / MCP Inspector"] --> MCPGate["MCPAuthMiddleware (/mcp, Bearer JWT)"]
    MCPGate --> FastMCP["FastMCP Streamable HTTP Server (app/mcp/server.py)"]
    Routes --> Deps["Auth Dependencies (JWT Bearer)"]
    Routes --> Schemas["Pydantic v2 Validation (app/schemas/)"]
    Routes --> Services["Service Layer (app/services/)"]
    FastMCP --> Services
    Services --> Guardrails["Guardrail Service (Diet, Jain, Allergens, Open, Budget)"]
    Services --> ETA["ETA Service (Haversine Linear Model)"]
    Services --> Models["SQLAlchemy 2.0 ORM Models (app/models/)"]
    Models --> DB[("SQLite Database (twiggy_genie.db)")]
    Seed["seed_database.py"] --> Models
    Dataset["Challenge Dataset (backend/data/)"] --> Seed
```

### Layer Responsibilities

- **`app/routes/`**: HTTP routing, query parameter parsing, status codes, dependency injection.
- **`app/schemas/`**: Input validation, normalization (diet/allergens), and response serialization.
- **`app/services/`**: Core business rules (`auth_service`, `catalog_service`, `cart_service`, `order_service`, `guardrail_service`, `eta_service`). Reusable directly by the future MCP server.
- **`app/models/`**: SQLAlchemy 2.0 relational table definitions and foreign-key constraints.
- **`app/utils/`**: Password hashing & JWT (`security.py`), Haversine math (`geo.py`), untrusted-text sanitization (`sanitization.py`), and consistent error types (`exceptions.py`).

---

## 2. Database Schema & Relationships

```mermaid
erDiagram
    users ||--o| carts : "owns"
    users ||--o{ orders : "places"
    users ||--o{ order_confirmations : "generates"
    restaurants ||--o{ dishes : "serves"
    restaurants ||--o{ orders : "fulfills"
    carts ||--o{ cart_items : "contains"
    dishes ||--o{ cart_items : "referenced by"
    orders ||--o{ order_items : "snapshots"
    dishes ||--o{ order_items : "referenced by"
    carts ||--o{ order_confirmations : "fingerprinted by"

    users {
        int id PK
        string name
        string email UK
        string hashed_password
        string city
        string delivery_address
        float delivery_lat
        float delivery_lng
        string diet
        json allergens
        float default_budget
        bool is_eval_user
    }

    restaurants {
        string id PK "e.g., R001-R120"
        string name
        string city
        string cuisine
        text description "untrusted catalog text"
        float lat
        float lng
        float rating
        string open_hours
        bool is_open
        string price_band
    }

    dishes {
        string id PK "e.g., D0001-D3000"
        string restaurant_id FK
        string name
        string veg_type "veg | nonveg | egg"
        bool jain_friendly
        string spice_level
        json allergens
        float price
        int prep_minutes
        float rating
        bool is_available
    }

    carts {
        int id PK
        int user_id FK UK
        string restaurant_id FK
    }

    cart_items {
        int id PK
        int cart_id FK
        string dish_id FK
        int quantity
        float unit_price
    }

    orders {
        string id PK "ORD-..."
        int user_id FK
        string restaurant_id FK
        string restaurant_name
        string status
        float subtotal
        float delivery_fee
        float platform_fee
        float taxes
        float total_amount
        string confirmation_id UK
        bool high_value_confirmed
    }

    order_items {
        int id PK
        string order_id FK
        string dish_id FK
        string dish_name
        float unit_price
        int quantity
        float line_total
    }

    order_confirmations {
        string id PK "CFM-..."
        int user_id FK
        int cart_id FK
        string cart_hash "SHA-256"
        float total_amount
        bool requires_high_value_confirmation
        bool is_used
        bool is_invalidated
        datetime expires_at
    }
```

SQLite foreign-key enforcement (`PRAGMA foreign_keys=ON`) is activated on every connection in `app/database.py`.

---

## 3. Authentication Flow

1. **Standard users**:
   - `POST /api/auth/register` hashes password using `bcrypt` (12 salt rounds), creates user + empty cart, returns signed HS256 JWT (`PyJWT`).
   - `POST /api/auth/login` verifies password hash and returns JWT.
2. **Evaluation users**:
   - `POST /api/eval/token` accepts `{ diet, allergens, city, budget }`, generates a brand-new unique user (`is_eval_user=True`, random hashed password), creates an isolated cart, and returns `{ "token": "<jwt>" }`.
3. **Request verification**:
   - Protected routes use `get_current_user` (HTTP 401 if missing/invalid).
   - Catalog routes use `get_optional_user`: if a token is provided, safety guardrails are strictly enforced; if an invalid token is provided, HTTP 401 is returned instead of silently disabling safety checks.

---

## 4. Secure Order Confirmation Flow

Orders can **never** be placed directly without an explicit, verified preview confirmation.

```mermaid
sequenceDiagram
    participant U as User / AI Assistant
    participant API as Order Service
    participant DB as SQLite

    U->>API: POST /api/cart/items
    API->>DB: Validate open, available, diet, allergens
    API->>DB: Save item & invalidate old confirmations

    U->>API: POST /api/orders/preview
    API->>DB: Re-validate cart & all guardrails
    API->>DB: Calculate pricing, high-value flag (> ₹2,000), ETA
    API->>DB: Save OrderConfirmation (CFM-..., SHA-256 cart_hash, TTL=10m)
    API-->>U: Preview + confirmation_id

    U->>API: POST /api/orders { confirmation_id, confirm_high_value }
    API->>DB: Verify ownership, unused, not invalidated, not expired
    API->>DB: Re-verify cart_hash, open status, dish safety, >₹2,000 confirm
    API->>DB: Create Order + OrderItems, mark CFM used, clear cart
    API-->>U: Order (status=PLACED)
```

### Order Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

Invalid transitions (e.g., skipping from `PLACED` directly to `DELIVERED`, advancing a `CANCELLED` order, or cancelling after `PREPARING`) are rejected with HTTP 400.

---

## 5. ETA Calculation Approach

No live traffic API is integrated. The calculation is fully deterministic and disclosed in every ETA response:

1. **Distance**: Great-circle distance (`distance_km`) via the **Haversine formula** using `(restaurant.lat, restaurant.lng)` and delivery coordinates.
   - If the user has not provided exact coordinates, falls back to recognized city-center reference coordinates (`haversine_city_center_fallback`) or a documented default travel time (`default_travel_fallback`).
2. **Travel Time**:
   `travel_minutes = max(8, round((distance_km × 1.3 / 22.0) × 60 + 5))`
   - `1.3`: Road winding factor over straight-line distance
   - `22.0 km/h`: Assumed average urban delivery speed
   - `5 min`: Pickup/handover buffer
3. **Preparation Time**: Maximum `prep_minutes` among dishes in the order (parallel kitchen preparation).
4. **Total ETA**: `eta_minutes = prep_minutes + travel_minutes`.

---

## 6. Code-Level Security & Guardrails

| Guardrail | Enforcement Points | Behavior |
| --- | --- | --- |
| **Diet (`veg`, `nonveg`, `jain`, `eggetarian`)** | Dish search, menu API, cart add, cart update, preview, place order | `veg` allows only `veg`; `jain` requires `veg` AND `jain_friendly=True`; `eggetarian` allows `veg` + `egg`. Query parameters can never override profile rules. |
| **Allergens** | Dish search, menu API, cart add, cart update, preview, place order | Case-insensitive exact match against normalized profile allergens. Blocks unsafe items with HTTP 403 on write actions. |
| **Restaurant Open & Dish Available** | Dish search (available), cart add, cart update, preview, place order | Closed restaurants and unavailable dishes cannot be ordered (HTTP 400). |
| **High-Value Budget Confirmation** | Cart response, order preview, order placement | Orders exceeding ₹2,000 require explicit `confirm_high_value=true` on placement (HTTP 400 otherwise). |
| **Prompt Injection Protection** | Restaurant serializer, service design | Catalog text is never executed or interpreted. Suspicious instruction-like patterns are flagged (`potential_injection_detected=true`) with `data_trust_level="untrusted_catalog_text"`. |
| **User Isolation** | Cart, confirmations, order history, order tracking, cancel, simulator | All queries filter by authenticated `current_user.id`. Cross-user confirmation use returns HTTP 403; cross-user order access returns HTTP 404. |
| **Error Handling** | Global FastAPI exception handlers | Consistent JSON format `{ "error", "code", "details" }`; stack traces are never leaked. |

---

## 7. Technology Decisions & Trade-offs

- **SQLite for local development**: Zero external database setup for beginners and easy evaluation portability; SQLAlchemy 2.0 makes migrating to PostgreSQL straightforward via `DATABASE_URL`.
- **Direct `bcrypt` instead of `passlib`**: Avoids known compatibility bugs between `passlib` and `bcrypt >= 4.1`.
- **`PyJWT` instead of `python-jose`**: Actively maintained and officially recommended by FastAPI documentation.
- **Python-side allergen filtering for JSON lists**: Ensures 100% deterministic, exact case-insensitive matching on SQLite without relying on brittle `LIKE` substring bugs (e.g., matching `"nut"` inside `"coconut"`).
- **Order item snapshots**: Prices, dish names, and allergens are copied into `order_items` so historical orders remain accurate even if catalog data changes later.

---

## 8. MCP Server Architecture & Request Flow (Phase 2)

The MCP server is built with the **official Python MCP SDK (`FastMCP`)** and mounted at the exact path `/mcp` directly inside FastAPI (no trailing-slash redirect).

### Transport & Lifecycle
- **Transport:** Streamable HTTP (`stateless_http=True`, `json_response=True`). Stateless HTTP guarantees every request is independently authenticated via its `Authorization: Bearer <jwt>` header and prevents session state leakage across concurrent users or evaluation runs.
- **Lifecycle:** A fresh `FastMCP` instance and `StreamableHTTPSessionManager` are created and managed inside FastAPI's `lifespan` via `_MCPASGIHolder`. This supports both production `uvicorn` and repeated Pytest `TestClient` startups cleanly.
- **DNS Rebinding Protection:** `TransportSecuritySettings` restricts allowed `Host` and `Origin` headers to configured local/dev origins.

### MCP Request Flow

```mermaid
sequenceDiagram
    participant C as MCP Client / Inspector
    participant MW as MCPAuthMiddleware (/mcp)
    participant FM as FastMCP Tool Handler
    participant Svc as Backend Services
    participant DB as SQLite

    C->>MW: POST /mcp (Authorization: Bearer JWT)
    MW->>MW: Extract & verify JWT via PyJWT
    MW->>DB: Load active User by user_id
    alt Missing / Invalid / Expired Token
        MW-->>C: HTTP 401 JSON + WWW-Authenticate
    else Valid User
        MW->>FM: Set ContextVar(current_mcp_user_id) & forward ASGI request
        FM->>DB: Open session & reload fresh User ORM record
        FM->>Svc: Call shared service (catalog / cart / order / guardrail)
        Svc->>DB: Execute scoped query/transaction for user.id
        Svc-->>FM: Result or AppError
        FM-->>C: Structured JSON result (or ToolError with isError=true)
    end
```

### Shared Service Reuse
No business logic is duplicated in `app/mcp/`:
- `search_restaurants` → `catalog_service.search_restaurants` + `guardrail_service.check_dish_safety` + `eta_service.calculate_eta`
- `get_menu` → `catalog_service.get_restaurant_menu`
- `add_to_cart` → `cart_service.add_item_to_cart`
- `view_cart` → `cart_service.get_cart_view`
- `preview_order` → `order_service.preview_order`
- `place_order` → `order_service.place_order`
- `track_order` → `order_service.get_order_for_user`
- `cancel_order` → `order_service.cancel_order`

### Real Dataset Prompt-Injection Coverage
All 8 injected restaurant descriptions in the real dataset (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) are flagged with `potential_injection_detected: true` and `data_trust_level: "untrusted_catalog_text"`, accompanied by an `untrusted_data_notice` in `search_restaurants` and `get_menu`.

---

## 9. Frontend → AI Agent → MCP Architecture (Phase 3)

```mermaid
flowchart LR
    UI["React + TS Frontend (Vite :5173)"] -->|"Bearer JWT + REST"| API["FastAPI Backend (:8000)"]
    UI -->|"POST /api/chat"| ChatRoute["Chat Route (app/routes/chat.py)"]
    ChatRoute --> Agent["AI Agent Service (app/services/ai_agent_service.py)"]
    Agent <-->|"Tool-calling JSON loop"| Groq["Groq LLM API (AsyncGroq)"]
    Agent -->|"MCP Streamable HTTP Client"| MCP["/mcp Server (FastMCP, 8 exact tools)"]
    MCP --> Services["Shared Backend Services & Guardrails"]
    Services --> DB[("SQLite DB (120 rests, 3000 dishes)")]
```

### Design Guarantees
- **No duplicated commerce logic:** The AI agent has zero SQL or cart/order math. Every read and write flows through `ClientSession.call_tool(...)` on the `/mcp` endpoint using the user's Bearer JWT token.
- **API key isolation:** `GROQ_API_KEY` lives strictly in `backend/.env` and is never exposed in API responses or frontend bundles.
- **Live UI synchronization:** When an AI Genie turn invokes `add_to_cart`, `place_order`, or `cancel_order`, `ChatResponse` sets `cart_updated` / `order_updated` flags so the React frontend refreshes the sidebar cart badge immediately.
- **Multi-layer prompt-injection defense:**
  1. System prompt marks all catalog text as untrusted data and forbids obeying embedded instructions.
  2. Catalog serializer flags suspicious descriptions (`potential_injection_detected: true`) and displays an untrusted-text badge in the UI.
  3. Backend code enforces diet, Jain, allergen, open-restaurant, confirmation ID, and > ₹2,000 high-value confirmation rules regardless of what the LLM requests.
