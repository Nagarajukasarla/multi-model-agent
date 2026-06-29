import logging
from tools.crawler import get_page_name

logger = logging.getLogger(__name__)

def get_referenced_pages(requirements: list) -> set:
    """
    Parses URLs from the requirements list and identifies all referenced pages.
    """
    referenced_pages = {"home"}  # Always include home page
    for req in requirements:
        url = req.get("url")
        if url:
            try:
                page_name = get_page_name(url)
                referenced_pages.add(page_name)
            except Exception as e:
                logger.warning(f"Could not parse page name from URL '{url}': {str(e)}")
    return referenced_pages

def filter_and_compress_locators(locators_map: dict, referenced_pages: set) -> dict:
    """
    Filters the locators map to only contain pages referenced in the requirements.
    Compresses each locator by stripping non-essential fields and removing null values
    to minimize prompt token count.
    """
    filtered = {}
    total_original = 0
    total_compressed = 0
    
    for page, locators in locators_map.items():
        total_original += len(locators) if isinstance(locators, list) else 1
        
        if page in referenced_pages:
            if not isinstance(locators, list):
                # Page load fail indicator or error object
                filtered[page] = locators
                total_compressed += 1
                continue
                
            compressed_list = []
            for loc in locators:
                # Essential locator identifiers
                compressed_loc = {
                    "tag": loc.get("tag"),
                    "id": loc.get("id"),
                    "name": loc.get("name"),
                    "data_testid": loc.get("data_testid"),
                    "text": loc.get("text")
                }
                # Keep only non-null values to save prompt space
                compressed_loc = {k: v for k, v in compressed_loc.items() if v is not None}
                if compressed_loc:
                    compressed_list.append(compressed_loc)
            
            filtered[page] = compressed_list
            total_compressed += len(compressed_list)
            
    logger.info(f"Locator Compression: Kept {len(filtered)}/{len(locators_map)} pages, reduced element count from {total_original} to {total_compressed} elements.")
    return filtered
