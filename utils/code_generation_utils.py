import os
import logging
from typing import Dict, Any, List
from utils.json_utils import read_json

logger = logging.getLogger(__name__)

def load_all_locators(locator_dir: str) -> Dict[str, Any]:
    """
    Iterates through all JSON files in the locator_dir, parses them,
    and returns a merged dictionary keyed by the page name (filename without .json).
    Logs warnings and continues if any file fails to parse.
    """
    locators_map = {}
    
    if not os.path.exists(locator_dir):
        logger.warning(f"Locator directory not found at '{locator_dir}'. Returning empty locators map.")
        return locators_map
        
    for filename in os.listdir(locator_dir):
        if filename.endswith(".json"):
            # Skip placeholder files if any
            if filename == ".gitkeep":
                continue
                
            page_name = os.path.splitext(filename)[0]
            filepath = os.path.join(locator_dir, filename)
            
            try:
                data = read_json(filepath)
                locators_map[page_name] = data
                logger.info(f"Loaded locators for page: {page_name}")
            except Exception as e:
                logger.warning(f"Unable to parse locator file '{filename}': {str(e)}. Skipping this file.")
                
    return locators_map

def save_generated_code(file_name: str, content: str, output_dir: str = "output/generated-tests") -> None:
    """
    Saves generated code string to a file inside output_dir, preserving format and using UTF-8.
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir, exist_ok=True)
        
    filepath = os.path.join(output_dir, file_name)
    
    # In case the file path contains inner folders (e.g. src/test/java/com/example/LoginTest.java)
    inner_dir = os.path.dirname(filepath)
    if inner_dir and not os.path.exists(inner_dir):
        os.makedirs(inner_dir, exist_ok=True)
        
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)

def print_generated_files(files: List[Dict[str, str]]) -> None:
    """
    Pretty prints the list of generated files to the console.
    """
    print("\n" + "="*30 + " GENERATED FILES " + "="*30)
    for file_info in files:
        file_name = file_info.get("file_name")
        if file_name:
            print(f" [OK] {file_name} generated")
    print("="*77 + "\n")
