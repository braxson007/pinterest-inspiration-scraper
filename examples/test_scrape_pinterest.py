import json
import os
import re
import sys
from seleniumbase import SB


def extract_pins_on_page(sb, query_text, suggestions_str, seen_pin_ids):
    """
    Helper function to parse and return all unique pins visible on the current page.
    """
    pin_cards = sb.find_elements('[data-test-id="pin"]')
    if not pin_cards:
        pin_cards = sb.find_elements("[data-test-pin-id]")
    if not pin_cards:
        pin_cards = sb.find_elements("a[href^='/pin/']")
        use_anchor_fallback = True
    else:
        use_anchor_fallback = False

    scraped_page_pins = []

    for card in pin_cards:
        try:
            # 1. Get the Pin link element and href URL
            if use_anchor_fallback:
                link_el = card
            else:
                link_el = card.find_element("css selector", 'a[href^="/pin/"]')
            
            href = link_el.get_attribute("href")
            if not href:
                continue

            # 2. Extract and sanitize Pin ID
            pin_id_match = re.search(r"/pin/(\d+)", href)
            if not pin_id_match:
                continue
            pin_id = pin_id_match.group(1)

            # Deduplicate
            if pin_id in seen_pin_ids:
                continue
            seen_pin_ids.add(pin_id)

            # 3. Extract description/title from the aria-label of the link
            aria_label = link_el.get_attribute("aria-label")
            description = ""
            if aria_label:
                # Clean the suffix " pin page" from the end
                description = aria_label.rsplit(" pin page", 1)[0].strip()

            # 4. Extract image elements (src and alt values)
            img_src = None
            img_alt = None
            try:
                img_el = card.find_element("tag name", "img")
                img_src = img_el.get_attribute("src")
                img_alt = img_el.get_attribute("alt")
            except Exception:
                pass

            # If no description in link, use the image alt text
            if not description and img_alt:
                description = img_alt.strip()

            scraped_page_pins.append({
                "pin_id": pin_id,
                "pin_url": href,
                "description": description,
                "image_src": img_src,
                "image_alt": img_alt,
                "suggestions": suggestions_str,
                "query": query_text
            })

        except Exception:
            continue

    return scraped_page_pins


def scrape_pinterest_search(query="birthday photoshoot nigeria", max_scrolls=6, output_file="pinterest_results.json"):
    """
    Scrapes Pinterest search pins using Undetected ChromeDriver (UC Mode) to bypass bot-detection.
    It scrapes the primary query, finds suggestion elements, clicks on each suggestion
    sequentially, and harvests those pins as well under their combined queries!
    """
    url = f"https://www.pinterest.com/search/pins/?q={query.replace(' ', '%20')}&rs=typed"
    
    print("\n" + "=" * 80)
    print(f"  PINTEREST UC SCRAPER - Query: '{query}'")
    print("=" * 80)
    print(f"[1/5] Launching Undetected ChromeDriver...")

    scraped_pins = []
    seen_pin_ids = set()

    with SB(uc=True, headless=True) as sb:
        sb.set_window_size(1920, 1080)
        
        print(f"[2/5] Navigating to primary search: {url}")
        sb.uc_open_with_reconnect(url, reconnect_time=5)
        
        print("[3/5] Waiting for Pinterest grid to load...")
        try:
            sb.wait_for_element_present('[data-test-id="pin"]', timeout=15)
            print("✓ Pinterest grid loaded successfully!")
        except Exception as e:
            sb.save_screenshot("pinterest_grid_load_failure.png")
            print("✗ Timeout waiting for pin elements. Saved debug screenshot: pinterest_grid_load_failure.png")
            raise e

        # Extract Search Suggestions from page first
        suggestion_texts = []
        try:
            suggestion_elements = sb.find_elements('[data-test-id="one-bar-module-3"] button')
            for el in suggestion_elements:
                text = el.text.strip() or el.get_attribute("innerText").strip()
                if text:
                    suggestion_texts.append(text)
            print(f"✓ Found search suggestions: {', '.join(suggestion_texts)}")
        except Exception as e:
            print(f"Warning: Could not extract search suggestions: {e}")
        
        suggestions_str = ", ".join(suggestion_texts)

        # Scroll & Scrape primary page first
        print(f"[4/5] Scrolling primary page {max_scrolls} times to load dynamic results...")
        for i in range(1, max_scrolls + 1):
            scroll_height = i * 1500
            sb.execute_script(f"window.scrollTo({{top: {scroll_height}, behavior: 'smooth'}});")
            sb.sleep(2.0)

        print("[5/5] Extracting primary Pin details...")
        primary_pins = extract_pins_on_page(sb, query, suggestions_str, seen_pin_ids)
        scraped_pins.extend(primary_pins)
        print(f"✓ Scraped {len(primary_pins)} unique pins from primary search!")

        # SEQUENTIAL SUGGESTION CLICK TRAVERSAL
        if suggestion_texts:
            print("\n" + "-" * 80)
            print("  STARTING SUGGESTION TRAVERSAL (PHYSICALLY CLICKING EACH SUGGESTION)")
            print("-" * 80)

            # Limit to top 5 suggestions to keep execution times reasonable
            for idx, s_text in enumerate(suggestion_texts[:5], 1):
                try:
                    print(f"\n[Suggestion {idx}/{len(suggestion_texts[:5])}] Scraping results for: '{s_text}'")
                    
                    # 1. Re-navigate to primary URL to reset search state and get clean clickable elements
                    sb.uc_open_with_reconnect(url, reconnect_time=4)
                    sb.wait_for_element_present('[data-test-id="one-bar-module-3"] button', timeout=10)
                    
                    # 2. Re-locate the buttons on the newly loaded page
                    buttons = sb.find_elements('[data-test-id="one-bar-module-3"] button')
                    
                    # 3. Find the one matching the suggestion text and click it
                    target_btn = None
                    for btn in buttons:
                        btn_txt = btn.text.strip() or btn.get_attribute("innerText").strip()
                        if btn_txt.lower() == s_text.lower():
                            target_btn = btn
                            break
                    
                    if target_btn:
                        print(f"👉 Physically clicking suggestion pill: '{s_text}'...")
                        sb.execute_script("arguments[0].click();", target_btn)
                        
                        # Wait for the navigated search page to load
                        sb.sleep(3.0)
                        sb.wait_for_element_present('[data-test-id="pin"]', timeout=10)
                        
                        # Construct navigated query text based on clicked suggestion pill
                        navigated_query = f"{s_text} {query}"
                        print(f"✓ Successfully navigated to clicked suggestion: '{navigated_query}'")
                        
                        # Scroll suggestion page 3 times to get fresh results
                        print(f"Scrolling suggestion page to load lazy images...")
                        for i in range(1, 4):
                            scroll_height = i * 1500
                            sb.execute_script(f"window.scrollTo({{top: {scroll_height}, behavior: 'smooth'}});")
                            sb.sleep(1.5)
                        
                        # Harvest suggestion page pins
                        s_pins = extract_pins_on_page(sb, navigated_query, suggestions_str, seen_pin_ids)
                        scraped_pins.extend(s_pins)
                        print(f"✓ Scraped {len(s_pins)} unique pins from suggestion page!")
                    else:
                        print(f"✗ Suggestion button '{s_text}' not found/clickable on main page.")
                        
                except Exception as ex:
                    print(f"⚠ Warning: Failed to process suggestion pill '{s_text}': {ex}")
                    continue

        # Save to JSON
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(scraped_pins, f, indent=4, ensure_ascii=False)
        print(f"\n✓ Successfully saved {len(scraped_pins)} total unique pins to: {output_file}")

        # Print premium terminal console summary
        print("\n" + "=" * 90)
        print(f"  PINTEREST SCRAPED DATA SUMMARY (WITH CLICKED SUGGESTIONS)")
        print("=" * 90)
        print(f"{'PIN ID':<20} | {'QUERY':<30} | {'DESCRIPTION / ALT TEXT':<30}")
        print("-" * 90)
        
        for item in scraped_pins[:20]:
            desc_trunc = item["description"][:27] + "..." if len(item["description"]) > 30 else item["description"]
            q_trunc = item["query"][:27] + "..." if len(item["query"]) > 30 else item["query"]
            print(f"{item['pin_id']:<20} | {q_trunc:<30} | {desc_trunc:<30}")
            
        if len(scraped_pins) > 20:
            print(f"... and {len(scraped_pins) - 20} more pins saved to {output_file}")
        print("=" * 90 + "\n")

        assert len(scraped_pins) > 0, "Error: No pins were extracted!"
        return scraped_pins


# Pytest compatibility
def test_scrape_pinterest_search():
    results = scrape_pinterest_search()
    assert len(results) > 0


if __name__ == "__main__":
    query_param = sys.argv[1] if len(sys.argv) > 1 else "birthday photoshoot nigeria"
    scrape_pinterest_search(query=query_param)
