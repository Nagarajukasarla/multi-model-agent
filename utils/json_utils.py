import json
import os
from typing import Any

def save_json(data: Any, filepath: str) -> None:
    """
    Saves the given data to a JSON file, creating parent directories if they don't exist.
    
    Args:
        data: The JSON-serializable data to save.
        filepath (str): The destination path for the JSON file.
    """
    directory = os.path.dirname(filepath)
    if directory and not os.path.exists(directory):
        os.makedirs(directory, exist_ok=True)
        
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)

def read_json(filepath: str) -> Any:
    """
    Reads and parses a JSON file.
    
    Args:
        filepath (str): The path to the JSON file.
        
    Returns:
        Any: The parsed JSON data.
    """
    if not os.path.exists(filepath):
        raise FileNotFoundError(f"JSON file not found at: {filepath}")
        
    with open(filepath, "r", encoding="utf-8") as f:
        return json.load(f)
