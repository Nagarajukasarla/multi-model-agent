import os
import logging

logger = logging.getLogger(__name__)

def read_all_files(directory: str) -> dict:
    """
    Recursively scans the directory and returns a dictionary where:
    - Key: Relative path of the file (from the directory root)
    - Value: Content of the file as string.
    Only text files (readable text) are loaded. If reading fails, it's skipped.
    """
    files_map = {}
    if not os.path.exists(directory):
        logger.warning(f"Directory not found: {directory}")
        return files_map

    for root, _, filenames in os.walk(directory):
        for filename in filenames:
            # Skip hidden/temporary files
            if filename.startswith(".") or filename == "Thumbs.db":
                continue
                
            filepath = os.path.join(root, filename)
            rel_path = os.path.relpath(filepath, directory)
            # Normalize to use forward slashes for cross-platform prompt consistency
            rel_path = rel_path.replace("\\", "/")
            
            try:
                with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
                files_map[rel_path] = content
            except Exception as e:
                logger.warning(f"Failed to read file {filepath}: {str(e)}")
                
    return files_map
