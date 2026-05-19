# 🎨 Stealth Pinterest Inspiration Scraper & Ingestion Pipeline

Easily scrape and ingest pinterest images and pins metadata into your supabase database. It runs on github actions and uses undetected chromedriver to bypass anti-bot measures.

The engine crawls search queries (e.g., birthday photoshoot ideas, bridal shower shoots, wedding photoshoots, etc.) on Pinterest, bypasses anti-bot barriers (Cloudflare, CAPTCHAs) using advanced browser fingerprint randomization, physically clicks dynamic suggestion pills to scrape deeper context, and bulk-upserts the normalized data into a **Supabase PostgreSQL** instance optimized for **Hybrid (FTS + Vector) Search**.

---

## 🍴 Upstream Fork Reference
This repository is a specialized downstream fork of **[SeleniumBase](https://github.com/seleniumbase/SeleniumBase)**, created by Michael Mintz. We leverage SeleniumBase's cutting-edge **CDP (Chrome DevTools Protocol) Mode** and **UC (Undetected ChromeDriver)** engines to achieve industrial-grade stealth automation capable of running continuously in headless cloud environments.

---

## 🏗️ System Architecture & Data Flow

```mermaid
graph TD
    A[GitHub Actions / Local Cron] -->|Trigger Engine| B(Python Sync Pipeline)
    B -->|Spin Up Headless Chrome| C[SeleniumBase CDP / UC Stealth]
    C -->|Secure Handshake| D[Pinterest Search Page]
    D -->|Extract Base Cards| E[Seen Pin Deduplicator]
    D -->|Find Dynamic Carousels| F[Dynamic Pill Clicks]
    F -->|Load Suggestion Page| G[Extract Deep Suggestion Cards]
    G --> E
    E -->|Clean Image Validator| H[REST Payload Compiler]
    H -->|Secure Auth via GHA Secrets| I[Supabase REST Endpoint]
    I -->|Optimized PostgreSQL UPSERT| J[(Supabase Postgres Database)]
```

---

## ⚡ Key Technical Features

### 1. **Advanced CDP & UC Stealth Handshake**
Modern anti-bot scripts (like Cloudflare Turnstile, Akamai, or PerimeterX) look for indicators like the `navigator.webdriver` flag or rapid execution footprints. This scraper utilizes:
*   **Fingerprint Randomization**: Modifies internal browser properties to perfectly mimic organic consumer browsers.
*   **CDP Commands**: Talks directly to the low-level Chrome engine via Chrome DevTools Protocol rather than using standard (and easily flagged) WebDriver APIs.
*   **Organic Human Emulation**: Implements curved mouse gestures and micro-delays before solving checkboxes or loading grids.

### 2. **Sequential Suggestion Pill Traversal**
To generate a comprehensive visual reference bank, the engine does not just scrape the base query:
*   It dynamically targets the dynamic carousel elements (`[data-test-id="one-bar-module-3"] button`).
*   It physically clicks through the top 5 suggestions sequentially inside headless Chrome, allowing the browser to load subsequent grids.
*   It combines query tokens (e.g. clicking "Dresses" under search query "birthday photoshoot ideas" dynamically registers as "Dresses birthday photoshoot ideas").

### 3. **Pruned & Normalized Database Schema**
We replaced flat JSON architectures with an optimized relational schema in Supabase Postgres to empower low-latency frontend searches:
*   **`search_queries` Table**: Stores distinct search strings, categories, and suggestion string arrays.
*   **`inspiration_pins` Table**: Holds specific pins (unique pin IDs, URLs, image sources, descriptions, and parent query associations).
*   **`fts_tsvector` Column**: An automated Postgres generated column compiled from `description` and `image_alt` texts.
*   **Vector Support (`pgvector`)**: Provisioned with a `vector(384)` column, fully prepped to accept CLIP or MiniLM image/text embeddings for semantic similarity scoring.

### 4. **HNSW & GIN Indexes**
*   **HNSW (Hierarchical Navigable Small World)**: Creates a lightning-fast vector index using `vector_cosine_ops` to enable instant similarity matching.
*   **GIN (Generalized Inverted Index)**: Indexes the generated tsvector column for rapid, linguistic full-text search.

---

## 📁 Repository Directory Structure

```
├── .github/workflows/
│   └── scrape_and_sync.yml     # Automated GitHub Actions Workflow (Cron & Manual)
├── examples/
│   ├── test_scrape_pinterest.py # Core UC Pinterest scraper engine
│   ├── import_to_supabase.py   # Bulk upsert integration & validation pipeline
│   └── setup_db.py             # Database DDL compiler (tables, indexes, functions)
├── .gitignore                  # Optimized to protect private credentials & logs
├── pyproject.toml              # Project dependency and environment configurations
└── requirements.txt            # Core python dependencies (SeleniumBase, Requests, pg8000)
```

---

## 🛠️ Local Installation & Development

### 1. Prerequisite Installations
Ensure you have Chrome installed on your operating system, then run:

```bash
# Clone the repository
git clone <your-repo-link>
cd SeleniumBase

# Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install required dependencies
pip install -r requirements.txt
```

### 2. Database Schema Setup
Ensure you have your Supabase PostgreSQL connection string ready, export it as `DATABASE_URL`, and execute the setup script:
1. Export the connection variable:
   ```bash
   export DATABASE_URL="postgresql://postgres.xxxx:yourpassword@aws-0-eu-west-1.pooler.supabase.com:6543/postgres"
   ```
2. Execute the schema configuration:
   ```bash
   python examples/setup_db.py
   ```
   *This connects via the `pg8000` driver, enables the `vector` extension, creates the tables, generates tsvector columns, and compiles the indexes and search functions.*

### 3. Running the Sync Locally
To pull and seed your database, define your Supabase credentials and target search queries. 

You can define `SEARCH_QUERIES` as a semi-colon separated list. It also supports dynamic category mapping using the `query|category` syntax:
```bash
export SUPABASE_URL="https://your-project-ref.supabase.co"
export SUPABASE_KEY="your-service-role-secret"

# (Optional) Custom search queries list with category mappings
export SEARCH_QUERIES="birthday photoshoot ideas|Birthdays; bridal shower shoots|Bridal; wedding photoshoots|Bridal"

python examples/import_to_supabase.py
```

---

## 🚀 Headless Deployment on GitHub Actions (Unlimited & Free)

Since GitHub Actions hosted runners are **100% free with unlimited minutes** for public repositories, you can run this scraper continuously on a scheduler without incurring local system overhead or server costs!

### 1. Setup GitHub Secrets
Push this repository to your public GitHub account, navigate to **Settings** -> **Secrets and variables** -> **Actions**, and add the following encrypted repository secrets:
*   `SUPABASE_URL`: The REST API endpoint of your Supabase project (e.g., `https://xxxx.supabase.co`).
*   `SUPABASE_KEY`: Your Supabase Service Role Secret Key (crucial for securely writing to database tables).
*   `DATABASE_URL`: (Optional) Your Supabase direct connection string (e.g., `postgresql://...`). If provided, the GitHub Actions runner will automatically execute the idempotent database setup script (`setup_db.py`) to initialize vector extensions, tables, indexes, and SQL search functions if they are not already set up.
*   `SEARCH_QUERIES`: (Optional) Semi-colon separated list of queries to scrape (e.g. `query1|category1; query2; query3`). Falls back to default queries if omitted.

### 2. Triggering Scrapes

This codebase comes with two separate GitHub Action pipelines to manage scraping flexibly:

*   **Pinterest Manual Scrape (On-Demand)**: Go to the **Actions** tab, select **Pinterest Manual Scrape** in the sidebar, and click **Run workflow**. 
    *   *Custom Queries*: You can optionally type queries directly into the text input box (e.g., `minimalist home decor|Interiors; modern summer outfits|Fashion`) to run a targeted crawl. If left blank, it automatically checks the dynamic database queue, then falls back to your environment seeds.
*   **Pinterest Daily Sync (Scheduled)**: Triggers automatically once every 24 hours (at 00:00 UTC) to fetch and process dynamic pending queries and sync defaults.
    *   *How to Disable/Enable*: You do not need to modify the code. Simply go to the **Actions** tab on your GitHub repository, click **Pinterest Daily Sync** in the sidebar, click the `...` (options) menu on the right, and select **Disable workflow** to pause it (or **Enable workflow** to turn it back on).

---

## 🔗 Dynamic Auto-Completion (Pending Queries)

Queries stored on the table are processed dynamically on every action cycle! If an external application requires an aesthetic that isn't cached in your database, it can simply insert a new row into the `pending_queries` Supabase table with `status = 'pending'`.

**How the Pipeline Handles It:**
1. **Database Queueing**: A query is stored on the table (e.g., `query: 'purple shirt outfits'`, `category: 'User Requested'`).
2. **Prioritized Ingestion**: On every GitHub Actions cycle (or manual run), the scraper dynamically processes queries stored on the table. It pulls all `pending` queries and prioritizes scraping them *before* any of the default environment seed queries.
3. **Auto-Completion**: Once the scraper extracts the new images and saves them into the `inspiration_pins` table, it instantly patches the original `pending_queries` row to `status = 'processed'`, preventing duplicate scrapes.

---

## 🔍 Database Search Functions
We compiled two SQL queries in your PostgreSQL schema that can be queried directly from your application using standard Supabase REST or JS SDK:

### A. Linguistic Hybrid Search (`search_inspiration`)
Matches terms with language-based stemming and ranks them by linguistic density:
```javascript
const { data, error } = await supabase.rpc('search_inspiration', {
  search_term: 'bridal outfit',
  limit_val: 20,
  offset_val: 0
});
```

### B. Semantic Similarity Search (`match_inspiration_semantically`)
Matches natural language embeddings with the stored 384-dimensional vector embedding column:
```javascript
const { data, error } = await supabase.rpc('match_inspiration_semantically', {
  query_embedding: [0.12, -0.05, ...], // 384-dim array
  match_threshold: 0.7,                // Cosine similarity cutoff
  match_count: 10                     // Number of results
});
```

---

## ⚖️ License & Attribution
*   **Core Scraping Core**: Forked and compiled from [SeleniumBase](https://github.com/seleniumbase/SeleniumBase), licensed under the MIT License.
*   **Specializations**: Custom-tailored for high-performance AI search inspiration database seeding.
