"""
File Utility Functions for Medical Diagnosis System

This module provides utility functions for file operations, including:
- File validation
- Directory operations
- File conversion
- Path handling
"""

import os
import shutil
import json
import logging
import hashlib
from pathlib import Path
from typing import List, Dict, Any, Optional, Union, Tuple

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

def ensure_directory(directory_path: str) -> bool:
    """
    Ensure that a directory exists, create it if it doesn't
    
    Args:
        directory_path: Path to the directory
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        os.makedirs(directory_path, exist_ok=True)
        return True
    except Exception as e:
        logger.error(f"Error creating directory {directory_path}: {str(e)}")
        return False

def list_files(directory_path: str, extensions: Optional[List[str]] = None, recursive: bool = False) -> List[str]:
    """
    List all files in a directory with optional extension filtering
    
    Args:
        directory_path: Path to the directory
        extensions: List of file extensions to include (e.g., ['.jpg', '.png'])
        recursive: Whether to search recursively in subdirectories
        
    Returns:
        List[str]: List of file paths
    """
    if not os.path.isdir(directory_path):
        logger.error(f"Directory not found: {directory_path}")
        return []
    
    file_list = []
    
    if recursive:
        for root, _, files in os.walk(directory_path):
            for file in files:
                file_path = os.path.join(root, file)
                if extensions is None or any(file.lower().endswith(ext.lower()) for ext in extensions):
                    file_list.append(file_path)
    else:
        for file in os.listdir(directory_path):
            file_path = os.path.join(directory_path, file)
            if os.path.isfile(file_path) and (extensions is None or any(file.lower().endswith(ext.lower()) for ext in extensions)):
                file_list.append(file_path)
    
    return file_list

def get_file_hash(file_path: str, algorithm: str = 'md5') -> str:
    """
    Calculate the hash of a file
    
    Args:
        file_path: Path to the file
        algorithm: Hash algorithm to use ('md5', 'sha1', 'sha256')
        
    Returns:
        str: Hash of the file
    """
    if not os.path.isfile(file_path):
        logger.error(f"File not found: {file_path}")
        return ""
    
    hash_algorithms = {
        'md5': hashlib.md5,
        'sha1': hashlib.sha1,
        'sha256': hashlib.sha256
    }
    
    if algorithm not in hash_algorithms:
        logger.error(f"Unsupported hash algorithm: {algorithm}")
        return ""
    
    hash_func = hash_algorithms[algorithm]()
    
    try:
        with open(file_path, 'rb') as f:
            # Read in chunks to handle large files
            for chunk in iter(lambda: f.read(4096), b''):
                hash_func.update(chunk)
        
        return hash_func.hexdigest()
    except Exception as e:
        logger.error(f"Error calculating hash for {file_path}: {str(e)}")
        return ""

def copy_file_with_metadata(src_path: str, dest_path: str) -> bool:
    """
    Copy a file while preserving metadata
    
    Args:
        src_path: Source file path
        dest_path: Destination file path
        
    Returns:
        bool: True if successful, False otherwise
    """
    if not os.path.isfile(src_path):
        logger.error(f"Source file not found: {src_path}")
        return False
    
    try:
        # Create destination directory if it doesn't exist
        dest_dir = os.path.dirname(dest_path)
        os.makedirs(dest_dir, exist_ok=True)
        
        # Copy the file with metadata
        shutil.copy2(src_path, dest_path)
        
        logger.info(f"Successfully copied {src_path} to {dest_path}")
        return True
    except Exception as e:
        logger.error(f"Error copying {src_path} to {dest_path}: {str(e)}")
        return False

def save_json(data: Any, file_path: str, indent: int = 2) -> bool:
    """
    Save data to a JSON file
    
    Args:
        data: Data to save
        file_path: Path to the file
        indent: JSON indentation level
        
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        # Create directory if it doesn't exist
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=indent)
        
        logger.info(f"Successfully saved JSON data to {file_path}")
        return True
    except Exception as e:
        logger.error(f"Error saving JSON data to {file_path}: {str(e)}")
        return False

def load_json(file_path: str) -> Dict[str, Any]:
    """
    Load data from a JSON file
    
    Args:
        file_path: Path to the file
        
    Returns:
        Dict: Loaded JSON data or empty dict if error
    """
    if not os.path.isfile(file_path):
        logger.error(f"JSON file not found: {file_path}")
        return {}
    
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        logger.info(f"Successfully loaded JSON data from {file_path}")
        return data
    except Exception as e:
        logger.error(f"Error loading JSON data from {file_path}: {str(e)}")
        return {}

def get_file_size(file_path: str, format: str = 'bytes') -> Union[int, float, str]:
    """
    Get the size of a file in various formats
    
    Args:
        file_path: Path to the file
        format: Format to return ('bytes', 'kb', 'mb', 'gb', 'auto')
        
    Returns:
        Union[int, float, str]: File size in the specified format
    """
    if not os.path.isfile(file_path):
        logger.error(f"File not found: {file_path}")
        return 0
    
    size_bytes = os.path.getsize(file_path)
    
    if format == 'bytes':
        return size_bytes
    elif format == 'kb':
        return size_bytes / 1024
    elif format == 'mb':
        return size_bytes / (1024 * 1024)
    elif format == 'gb':
        return size_bytes / (1024 * 1024 * 1024)
    elif format == 'auto':
        # Automatically choose the best unit
        if size_bytes < 1024:
            return f"{size_bytes} bytes"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.2f} KB"
        elif size_bytes < 1024 * 1024 * 1024:
            return f"{size_bytes / (1024 * 1024):.2f} MB"
        else:
            return f"{size_bytes / (1024 * 1024 * 1024):.2f} GB"
    else:
        logger.error(f"Unsupported format: {format}")
        return size_bytes

def get_relative_path(file_path: str, base_path: str) -> str:
    """
    Get the relative path from base_path to file_path
    
    Args:
        file_path: Absolute path to the file
        base_path: Base directory path
        
    Returns:
        str: Relative path
    """
    try:
        return os.path.relpath(file_path, base_path)
    except Exception as e:
        logger.error(f"Error getting relative path: {str(e)}")
        return file_path

def is_valid_file_type(file_path: str, allowed_extensions: List[str]) -> bool:
    """
    Check if a file has an allowed extension
    
    Args:
        file_path: Path to the file
        allowed_extensions: List of allowed extensions (e.g., ['.jpg', '.png'])
        
    Returns:
        bool: True if file has an allowed extension, False otherwise
    """
    if not os.path.isfile(file_path):
        return False
    
    ext = os.path.splitext(file_path)[1].lower()
    return ext in [ext.lower() for ext in allowed_extensions]

def create_unique_filename(directory: str, base_name: str, extension: str) -> str:
    """
    Create a unique filename in the specified directory
    
    Args:
        directory: Directory path
        base_name: Base name for the file
        extension: File extension (with or without dot)
        
    Returns:
        str: Unique filename
    """
    # Ensure extension starts with a dot
    if not extension.startswith('.'):
        extension = '.' + extension
    
    # Clean base_name to ensure it's a valid filename
    base_name = ''.join(c for c in base_name if c.isalnum() or c in ' _-')
    base_name = base_name.strip().replace(' ', '_')
    
    # Create initial filename
    filename = f"{base_name}{extension}"
    full_path = os.path.join(directory, filename)
    
    # If the file doesn't exist, return the initial filename
    if not os.path.exists(full_path):
        return filename
    
    # Otherwise, append a number to make it unique
    counter = 1
    while True:
        filename = f"{base_name}_{counter}{extension}"
        full_path = os.path.join(directory, filename)
        
        if not os.path.exists(full_path):
            return filename
        
        counter += 1

def get_directory_size(directory_path: str, format: str = 'bytes') -> Union[int, float, str]:
    """
    Calculate the total size of all files in a directory
    
    Args:
        directory_path: Path to the directory
        format: Format to return ('bytes', 'kb', 'mb', 'gb', 'auto')
        
    Returns:
        Union[int, float, str]: Directory size in the specified format
    """
    if not os.path.isdir(directory_path):
        logger.error(f"Directory not found: {directory_path}")
        return 0
    
    total_size = 0
    
    for dirpath, _, filenames in os.walk(directory_path):
        for filename in filenames:
            file_path = os.path.join(dirpath, filename)
            if os.path.isfile(file_path):
                total_size += os.path.getsize(file_path)
    
    if format == 'bytes':
        return total_size
    elif format == 'kb':
        return total_size / 1024
    elif format == 'mb':
        return total_size / (1024 * 1024)
    elif format == 'gb':
        return total_size / (1024 * 1024 * 1024)
    elif format == 'auto':
        # Automatically choose the best unit
        if total_size < 1024:
            return f"{total_size} bytes"
        elif total_size < 1024 * 1024:
            return f"{total_size / 1024:.2f} KB"
        elif total_size < 1024 * 1024 * 1024:
            return f"{total_size / (1024 * 1024):.2f} MB"
        else:
            return f"{total_size / (1024 * 1024 * 1024):.2f} GB"
    else:
        logger.error(f"Unsupported format: {format}")
        return total_size


if __name__ == "__main__":
    # Example usage
    print("File Utilities Module")
    
    # List all Python files in the current directory
    python_files = list_files(".", extensions=[".py"], recursive=False)
    print(f"Python files: {python_files}")
    
    # Get size of this file
    this_file = __file__
    size = get_file_size(this_file, format='auto')
    print(f"Size of {this_file}: {size}")
