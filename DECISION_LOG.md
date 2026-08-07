# Architectural Decision Log

## Context
Skylark Drones requires a founder-level Business Intelligence Agent capable of ingesting data from two monday.com boards (**Deal Funnel Data** and **Work Order Tracker Data**), executing data cleaning and analytics, and presenting insights through both an interactive web UI and an API.

---

## Key Assumptions

- **Column naming stability**: Assumed monday.com board column names remain reasonably stable across exports. `data_cleaner.py` uses a canonical alias dictionary (`DEAL_ALIASES`, `WORK_ORDER_ALIASES`) to tolerate known variations — this is more resilient than positional column reading but does require alias updates if column names diverge significantly.

- **Scope of "founder-level question"**: Assumed this means revenue, pipeline, sector, and operational metrics phrased conversationally (e.g. "How's our pipeline?", "Which sectors perform best?"), not deep multi-step cross-board analysis or drill-down by individual masked entity.

- **Definition of a "duplicate" record**: Assumed a duplicate means identical values across business-field columns within an item, explicitly excluding monday.com's own metadata fields (`item_id`, `created_at`, `updated_at`, `group_id`, `group_title`) which are unique per item by design and would prevent any business-level dedup from firing.

- **Deal Stage probability convention**: Assumed Deal Stage values follow a consistent lettered-prefix convention (A./B./C./…/K.) for closure probability weighting in `analytics.py`. Stages not matching any known prefix safely default to `0.0` probability weight rather than raising an error.

---

## Key Decisions

### 1. monday.com GraphQL API as Runtime Data Source
- **Decision**: Query monday.com dynamically using GraphQL API pagination (`items_page`). Do NOT read static Excel files at runtime.
- **Rationale**: Excel files serve only as schema reference. Live data ensures the BI agent always reflects real-time pipeline changes and work order updates. Integration is strictly **READ ONLY**.

### 2. Flask + Jinja2 + Plotly for the Web Interface
- **Decision**: Use Flask with Jinja2 server-side rendering and Plotly JS CDN for interactive charts.
- **Rationale**: Flask provides a fast, standard, lightweight web framework without heavy frontend build steps. Rendering charts server-side as JSON strings passed into Plotly JS keeps client-side JS lightweight and fast.

### 3. FastAPI for Microservice API
- **Decision**: Expose structured REST endpoints (`/summary`, `/pipeline`, `/revenue`, `/projects`, `/customers`, `/sectors`, `/ask`, `/export`) via FastAPI.
- **Rationale**: FastAPI provides automatic OpenAPI/Swagger documentation, fast asynchronous execution, clean Pydantic request validation, and clean JSON/CSV streaming export.

### 4. Rule-Based Routing First, LLM Fallback Second
- **Decision**: Match user questions to specific analytics domains using keyword rules (e.g. `pipeline`, `revenue`, `projects`, `sectors`, `customers`). If matched, return deterministic, pre-computed analytics summaries immediately. If unmatched, summarize aggregate JSON and pass to Groq LLM (`llama-3.3-70b-versatile`).
- **Rationale**: Eliminates LLM latency and hallucination risk for standard business metrics. Never sends raw monday.com rows to third-party APIs.

### 5. Handling Messy Real-World Data
- **Decision**: Normalize column names via a canonical alias dictionary (`DEAL_ALIASES`, `WORK_ORDER_ALIASES`), strip currency symbols/commas, convert status text to clean enums (`Open`, `Won`, `Dead`, `Completed`), parse mixed date formats, and safely ignore metadata columns when filtering duplicate Excel header rows.
- **Rationale**: Live monday.com boards contain mixed casing, user input typos, and legacy Excel header rows. In-memory cleaning ensures resilient downstream analytics.

---

## Interpretation of "Leadership Updates"

The assignment requirement for "leadership updates" was interpreted as the **`leadership_summary` analytics section** in `analytics.py`. This produces a structured, snapshot-style report containing:
- **Headline KPIs**: open pipeline value, weighted pipeline, collection rate, project completion rate
- **Watchouts**: stale open deals, receivables outstanding, attention-needed work orders
- **Opportunities**: top sector by pipeline, top sector by work-order revenue
- **Recommended actions**: three concise action bullets derived from the data

This structure was chosen over a generated slide deck or PDF export because it mirrors how a founder actually reads a weekly update — concise, action-oriented, scannable in under 60 seconds. It also feeds directly into the AI answer for the `/ask` endpoint, so a founder can ask "prepare a leadership summary" conversationally and receive the same content. A PDF/slide export remains a natural future enhancement once the structured data is stable.

---

## Tradeoffs & Future Enhancements

- **Caching**: 300-second TTL cache in memory reduces API complexity usage against monday.com rate limits. Future enhancement: Redis cache for multi-worker deployments.
- **Webhooks**: Currently polling/TTL cache. Future enhancement: Subscribe to monday.com webhooks to invalidate cache instantly on item updates.
- **Customer/client cross-board join limitation**: `top_customers()` in `analytics.py` reports work-order customers and deal clients as **separate ranked lists** rather than a unified view. This is because the two boards use different masked identifier families (`WOCOMPANY_XXX` vs `DEALCLIENT_XXX`) with no reliable shared key. A future enhancement would be a fuzzy-match or a manual mapping table if a shared customer identifier becomes available across boards.
