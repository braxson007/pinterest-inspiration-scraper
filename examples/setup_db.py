import os
import re
import sys
import pg8000.dbapi

DB_URL = os.getenv("DATABASE_URL")
if DB_URL:
    DB_URL = DB_URL.strip()


def run_setup():
    print("\n" + "=" * 80)
    print("  SUPABASE POSTGRESQL INITIAL DATABASE ARCHITECTURE SETUP")
    print("=" * 80)

    if not DB_URL:
        print("✗ Error: DATABASE_URL environment variable is not defined!")
        print("  Please set it before running the setup script, e.g.:")
        print("  export DATABASE_URL='postgresql://postgres.xxxx:yourpassword@aws-0-eu-west-1.pooler.supabase.com:6543/postgres'")
        sys.exit(1)

    # Parse connection details from connection string
    pattern = re.compile(r"postgresql://(?P<user>[^:]+):(?P<password>[^@]+)@(?P<host>[^:]+):(?P<port>\d+)/(?P<database>.+)")
    match = pattern.match(DB_URL)
    if not match:
        print("✗ Error: Invalid PostgreSQL connection string format.")
        sys.exit(1)

    creds = match.groupdict()
    
    print("[1/5] Connecting to Supabase Postgres database...")
    try:
        conn = pg8000.dbapi.connect(
            user=creds["user"],
            password=creds["password"],
            host=creds["host"],
            port=int(creds["port"]),
            database=creds["database"]
        )
        cursor = conn.cursor()
        print("✓ Connected successfully!")
    except Exception as e:
        print(f"✗ Connection failed: {e}")
        sys.exit(1)

    print("\n[2/5] Enabling extensions and checking existing schema...")
    try:
        # Check if tables already exist to prevent wiping scraped data
        cursor.execute("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_name = 'search_queries'
            );
        """)
        queries_exist = cursor.fetchone()[0]
        
        cursor.execute("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_name = 'inspiration_pins'
            );
        """)
        pins_exist = cursor.fetchone()[0]
        cursor.execute("""
            SELECT EXISTS (
                SELECT FROM information_schema.tables 
                WHERE table_name = 'pending_queries'
            );
        """)
        pending_exist = cursor.fetchone()[0]
        
        if queries_exist and pins_exist:
            if not pending_exist:
                print("\n[UPGRADE] Adding new 'pending_queries' table to existing schema...")
                cursor.execute("""
                create table pending_queries (
                    id uuid default gen_random_uuid() primary key,
                    query text not null unique,
                    category text not null,
                    status text default 'pending',
                    created_at timestamp with time zone default timezone('utc'::text, now()) not null
                );
                """)
                conn.commit()
                print("✓ 'pending_queries' table created successfully.")
                
            print("✓ Database tables 'search_queries', 'inspiration_pins', and 'pending_queries' are fully provisioned and healthy!")
            print("  Skipping dynamic build pipeline to prevent overwriting active database data.")
            cursor.close()
            conn.close()
            sys.exit(0)
            
        # pgvector must be enabled first
        cursor.execute("create extension if not exists vector;")
        conn.commit()
        print("✓ Checked schema (clean setup required) & successfully enabled pgvector extension.")
    except Exception as e:
        conn.rollback()
        print(f"✗ Failed setting up extensions/schema check: {e}")
        sys.exit(1)

    print("\n[3/5] Creating normalized table structures...")
    try:
        # Create search_queries table
        cursor.execute("""
        create table search_queries (
            id uuid default gen_random_uuid() primary key,
            query text not null unique,
            category text not null,
            suggestions text[] default '{}'::text[],
            created_at timestamp with time zone default timezone('utc'::text, now()) not null
        );
        """)
        
        # Create normalized inspiration_pins table (suggestions omitted as optimized)
        cursor.execute("""
        create table inspiration_pins (
            id uuid default gen_random_uuid() primary key,
            pin_id text not null unique,
            pin_url text not null,
            image_src text not null,
            image_alt text,
            description text,
            query_id uuid references search_queries(id) on delete cascade,
            embedding vector(384), 
            created_at timestamp with time zone default timezone('utc'::text, now()) not null
        );
        """)
        
        # Create pending_queries table for dynamic database queuing insertions
        cursor.execute("""
        create table pending_queries (
            id uuid default gen_random_uuid() primary key,
            query text not null unique,
            category text not null,
            status text default 'pending',
            created_at timestamp with time zone default timezone('utc'::text, now()) not null
        );
        """)
        conn.commit()
        print("✓ Tables 'search_queries', 'inspiration_pins', and 'pending_queries' created successfully.")
    except Exception as e:
        conn.rollback()
        print(f"✗ Failed to create tables: {e}")
        sys.exit(1)

    print("\n[4/5] Constructing search fields and high-performance indexes...")
    try:
        # Add generated fts_tsvector column for exact text matching
        cursor.execute("""
        alter table inspiration_pins add column fts_tsvector tsvector 
            generated always as (
                to_tsvector('english', 
                    coalesce(description, '') || ' ' || 
                    coalesce(image_alt, '')
                )
            ) stored;
        """)
        
        # Create GIN Index for rapid FTS lookup
        cursor.execute("create index inspiration_pins_fts_idx on inspiration_pins using gin(fts_tsvector);")
        
        # Create core lookup indexes
        cursor.execute("create index idx_pins_pin_id on inspiration_pins(pin_id);")
        cursor.execute("create index idx_pins_query_id on inspiration_pins(query_id);")
        cursor.execute("create index idx_pins_created_at on inspiration_pins(created_at desc);")
        
        # Create HNSW Vector Index for instant cosine similarity semantic search
        cursor.execute("create index inspiration_pins_embedding_hnsw_idx on inspiration_pins using hnsw (embedding vector_cosine_ops);")
        
        conn.commit()
        print("✓ Generated tsvector search column & successfully compiled all GIN, lookup, and HNSW indexes.")
    except Exception as e:
        conn.rollback()
        print(f"✗ Failed to build indexing structures: {e}")
        sys.exit(1)

    print("\n[5/5] Compiling premium database search functions...")
    try:
        # Compile Search Function A: Keyword Search
        cursor.execute("""
        create or replace function search_inspiration(
          search_term text,
          limit_val int default 20,
          offset_val int default 0
        )
        returns table (
          id uuid,
          pin_id text,
          pin_url text,
          image_src text,
          image_alt text,
          description text,
          rank real
        ) 
        language sql stable as $$
          select 
            id,
            pin_id,
            pin_url,
            image_src,
            image_alt,
            description,
            ts_rank(fts_tsvector, websearch_to_tsquery('english', search_term)) as rank
          from inspiration_pins
          where 
            fts_tsvector @@ websearch_to_tsquery('english', search_term)
            or description ilike '%' || search_term || '%'
            or image_alt ilike '%' || search_term || '%'
          order by rank desc, created_at desc
          limit limit_val
          offset offset_val;
        $$;
        """)

        # Compile Search Function B: Semantic Vector Search
        cursor.execute("""
        create or replace function match_inspiration_semantically (
          query_embedding vector(384),
          match_threshold float,
          match_count int
        )
        returns table (
          id uuid,
          pin_id text,
          pin_url text,
          image_src text,
          image_alt text,
          description text,
          similarity float
        )
        language sql stable as $$
          select
            id,
            pin_id,
            pin_url,
            image_src,
            image_alt,
            description,
            1 - (inspiration_pins.embedding <=> query_embedding) as similarity
          from inspiration_pins
          where 1 - (inspiration_pins.embedding <=> query_embedding) > match_threshold
          order by inspiration_pins.embedding <=> query_embedding
          limit match_count;
        $$;
        """)
        
        conn.commit()
        print("✓ Compiled standard hybrid search ('search_inspiration') and semantic similarity matching ('match_inspiration_semantically') successfully.")
    except Exception as e:
        conn.rollback()
        print(f"✗ Failed to compile SQL functions: {e}")
        sys.exit(1)

    print("\n" + "=" * 80)
    print("  ✓ SUCCESS: Database fully configured and indexed for hybrid/semantic search!")
    print("=" * 80 + "\n")
    
    cursor.close()
    conn.close()


if __name__ == "__main__":
    run_setup()
