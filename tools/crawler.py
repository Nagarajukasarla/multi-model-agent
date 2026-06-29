import os
import urllib.parse
import logging
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from utils.json_utils import save_json

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

def get_page_name(url: str) -> str:
    """
    Parses a URL and returns a clean, safe page name for file saving.
    Example: https://shop.example.com/register -> register
             https://shop.example.com -> home
    """
    try:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path.strip('/')
        if not path:
            return "home"
        
        # Replace non-alphanumeric characters with underscores
        name = "".join([c if c.isalnum() else "_" for c in path])
        while "__" in name:
            name = name.replace("__", "_")
        return name.strip("_") or "home"
    except Exception:
        return "unknown_page"

def extract_locators(url: str) -> None:
    """
    Crawls a URL using Selenium in headless mode, extracts interactive/testable 
    elements and their locators, and saves them to output/locators/<page_name>.json.
    """
    page_name = get_page_name(url)
    output_filepath = os.path.join("output", "locators", f"{page_name}.json")
    
    logger.info(f"Starting locator extraction for URL: {url}")
    
    chrome_options = Options()
    chrome_options.add_argument("--headless")
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--no-sandbox")
    chrome_options.add_argument("--disable-dev-shm-usage")
    chrome_options.add_argument("--log-level=3")  # Minimize browser logs
    chrome_options.page_load_strategy = 'eager'  # Return immediately after DOM is parsed to speed up crawls and avoid timeouts
    
    driver = None
    try:
        # Selenium 4 manager installs driver automatically
        driver = webdriver.Chrome(options=chrome_options)
        driver.set_page_load_timeout(15)  # Set a reasonable timeout
        
        driver.get(url)
        
        # Define CSS selector for interactive elements and elements with identifier attributes
        selectors = [
            "a", "button", "input", "select", "textarea", "form",
            "[id]", "[name]", "[role]", "[data-testid]", "[onclick]"
        ]
        css_selector = ", ".join(selectors)
        
        elements = driver.find_elements(By.CSS_SELECTOR, css_selector)
        locators = []
        
        for elem in elements:
            try:
                tag = elem.tag_name
                element_id = elem.get_attribute("id")
                name = elem.get_attribute("name")
                text = elem.text.strip() if elem.text else ""
                class_attr = elem.get_attribute("class")
                aria_label = elem.get_attribute("aria-label")
                placeholder = elem.get_attribute("placeholder")
                role = elem.get_attribute("role")
                data_testid = elem.get_attribute("data-testid")
                elem_type = elem.get_attribute("type")
                
                # Filter out elements that have absolutely no useful identifiers
                if not any([element_id, name, text, aria_label, placeholder, data_testid]):
                    continue
                    
                locators.append({
                    "tag": tag,
                    "id": element_id or None,
                    "name": name or None,
                    "text": text if len(text) < 100 else f"{text[:97]}...",
                    "class": class_attr or None,
                    "aria_label": aria_label or None,
                    "placeholder": placeholder or None,
                    "role": role or None,
                    "data_testid": data_testid or None,
                    "type": elem_type or None
                })
            except Exception:
                # Ignore stale or problematic elements during iteration
                continue
                
        # Deduplicate elements by content to keep clean output
        unique_locators = []
        seen = set()
        for loc in locators:
            # Create a signature for the locator
            signature = (loc["tag"], loc["id"], loc["name"], loc["text"], loc["data_testid"])
            if signature not in seen:
                seen.add(signature)
                unique_locators.append(loc)
                
        # Save output
        save_json(unique_locators, output_filepath)
        logger.info(f"Successfully extracted {len(unique_locators)} locators. Saved to: {output_filepath}")
        
    except Exception as e:
        logger.warning(f"Failed to crawl URL '{url}': {str(e)}. Skipping crawler execution for this URL.")
        # Create an empty or status JSON file so that the workflow is completed cleanly
        save_json({
            "url": url,
            "status": "failed_to_load",
            "error": str(e),
            "locators": []
        }, output_filepath)
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
