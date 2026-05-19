import json
import os
import sys
import requests

# Import the Pinterest scraping function we built earlier
try:
    from examples.test_scrape_pinterest import scrape_pinterest_search
except ImportError:
    # Handle direct directory inclusion check
    sys.path.append(os.path.dirname(os.path.abspath(__file__)))
    from test_scrape_pinterest import scrape_pinterest_search


# Load Supabase Credentials from standard environment variables
SUPABASE_URL = os.getenv("SUPABASE_URL")
if SUPABASE_URL:
    SUPABASE_URL = SUPABASE_URL.strip()

SUPABASE_KEY = os.getenv("SUPABASE_KEY")  # Use Service Role Key for secure write access
if SUPABASE_KEY:
    SUPABASE_KEY = SUPABASE_KEY.strip()


def fetch_pending_queries():
    """Fetches un-processed queries dynamically requested from the database table."""
    if not SUPABASE_URL or not SUPABASE_KEY: return []
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json"
    }
    url = f"{SUPABASE_URL}/rest/v1/pending_queries?status=eq.pending&select=id,query,category"
    try:
        response = requests.get(url, headers=headers)
        if response.status_code == 200:
            return response.json()
    except Exception:
        pass
    return []

def mark_pending_query_processed(pending_id):
    """Marks a dynamic frontend query as completed in the pending_queries table."""
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json"
    }
    url = f"{SUPABASE_URL}/rest/v1/pending_queries?id=eq.{pending_id}"
    try:
        requests.patch(url, headers=headers, json={"status": "processed"})
    except Exception:
        pass


def upload_query_to_supabase(query, category, suggestions):
    """
    Upserts a search query into the search_queries table in Supabase.
    Returns the generated UUID of the inserted query.
    """
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=representation"  # Upserts on unique index and returns row
    }
    
    # Format suggestions text array for PostgreSQL array input
    s_list = [s.strip() for s in suggestions.split(",") if s.strip()]
    
    payload = {
        "query": query,
        "category": category,
        "suggestions": s_list
    }
    
    url = f"{SUPABASE_URL}/rest/v1/search_queries"
    response = requests.post(url, headers=headers, json=payload)
    
    if response.status_code in [200, 201]:
        res_json = response.json()
        if res_json:
            return res_json[0]["id"]
            
    # If the representation header wasn't honored (e.g. read replica limits), select it
    select_headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
    }
    select_url = f"{SUPABASE_URL}/rest/v1/search_queries?query=eq.{requests.utils.quote(query)}"
    response = requests.get(select_url, headers=select_headers)
    if response.status_code == 200:
        res_json = response.json()
        if res_json:
            return res_json[0]["id"]
            
    raise Exception(f"Failed to upsert query record in Supabase: {response.text}")


def upload_pins_to_supabase(pins, query_id):
    """
    Bulk uploads parsed pins associated with a query_id into the inspiration_pins table.
    Bypasses duplicates on pin_id automatically.
    """
    if not pins:
        return
        
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates"  # Ignore duplicate insert conflicts based on unique pin_id
    }
    
    payload = []
    for pin in pins:
        if not pin.get("image_src"):
            continue  # Skip pins without image sources to prevent null constraint violations
        payload.append({
            "pin_id": pin["pin_id"],
            "pin_url": pin["pin_url"],
            "image_src": pin["image_src"],
            "image_alt": pin.get("image_alt"),
            "description": pin.get("description"),
            "query_id": query_id
        })
        
    url = f"{SUPABASE_URL}/rest/v1/inspiration_pins?on_conflict=pin_id"
    response = requests.post(url, headers=headers, json=payload)
    if response.status_code not in [200, 201]:
        print(f"✗ Failed to upload pins block to Supabase: {response.text}")
    else:
        print(f"✓ Uploaded {len(payload)} unique pins associated with query to Supabase!")


def run_pipeline(queries_with_categories, max_scrolls=3):
    """
    Iterates over queries, executes the Undetected ChromeDriver scraper, 
    and writes results directly into Supabase in real-time.
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        print("\n" + "!" * 80)
        print("  ERROR: SUPABASE_URL and SUPABASE_KEY environment variables must be defined!")
        print("  Example run:")
        print("  export SUPABASE_URL='https://your-project.supabase.co'")
        print("  export SUPABASE_KEY='your-service-role-key'")
        print("  python3 examples/import_to_supabase.py")
        print("!" * 80 + "\n")
        return
        
    print("\n" + "=" * 80)
    print("  SUPABASE PIPELINE INITIALIZED - RUNNING PINTEREST SYNC ENGINE")
    print("=" * 80)
    
    for idx, q_item in enumerate(queries_with_categories, 1):
        query = q_item["query"]
        category = q_item["category"]
        
        print(f"\n[Task {idx}/{len(queries_with_categories)}] Syncing '{query}' under category '{category}'...")
        
        try:
            # 1. Run SeleniumBase UC Scraper to fetch Pin items
            # (Keeping scrolls minimal to run multiple queries sequentially without delays)
            pins = scrape_pinterest_search(query=query, max_scrolls=max_scrolls)
            
            if not pins:
                print(f"No elements extracted for query '{query}'. Skipping database sync.")
                continue
                
            # Extract suggestions from the first card to use as parent query suggestions
            query_suggestions = pins[0]["suggestions"]
            
            # 2. Upload search query to Supabase and get query ID
            query_id = upload_query_to_supabase(query, category, query_suggestions)
            
            # 3. Bulk upload the parsed pin assets to Supabase
            upload_pins_to_supabase(pins, query_id)
            
            # 4. If this was a dynamically requested query, mark as processed
            pending_id = q_item.get("pending_id")
            if pending_id:
                mark_pending_query_processed(pending_id)
                print(f"✓ Marked dynamic pending query as processed!")
            
            print(f"✓ Finished successfully processing task '{query}'!")
            
        except Exception as e:
            print(f"✗ Exception raised during processing of task '{query}': {e}")
            continue

    print("\n" + "=" * 80)
    print("  PIPELINE COMPLETION SUMMARY: Sync finished!")
    print("=" * 80 + "\n")


if __name__ == "__main__":
    # Load search queries list from environment variable (semi-colon separated), falling back to a default set
    env_queries = os.getenv("SEARCH_QUERIES")
    if env_queries:
        env_queries = env_queries.strip()
        SEED_TASKS = []
        for q_item in env_queries.split(";"):
            q_clean = q_item.strip()
            if q_clean:
                # Support category parsing via pipe sign (e.g. "query|category")
                if "|" in q_clean:
                    parts = q_clean.split("|")
                    SEED_TASKS.append({"query": parts[0].strip(), "category": parts[1].strip()})
                else:
                    SEED_TASKS.append({"query": q_clean, "category": "General"})
    else:
        # Failsafe default list if environment is not set
        SEED_TASKS = [
            {"query": "birthday photoshoot ideas", "category": "Birthdays & Milestones"},
            {"query": "graduation photoshoot ideas", "category": "Birthdays & Milestones"},
            {"query": "wedding photoshoots", "category": "Bridal"}
        ]
    
    # Fetch dynamically requested pending queries from Supabase
    pending_db_tasks = fetch_pending_queries()
    for p in pending_db_tasks:
        print(f"Found dynamic pending query from database table: {p['query']}")

    # Build execution task list (Prioritize pending dynamic queries)
    execution_tasks = []
    for p in pending_db_tasks:
        execution_tasks.append({
            "query": p["query"], 
            "category": p["category"], 
            "pending_id": p["id"]
        })
        
    execution_tasks.extend(SEED_TASKS)
    
    run_pipeline(execution_tasks, max_scrolls=3)
