"""
Output formatting helpers for CLI.

Provides:
- Table formatting (credential lists, audit reports)
- JSON output (for scripting/automation)
- Text wrapping and truncation
"""

import json
from typing import List, Dict, Any, Optional


def format_table(
    headers: List[str],
    rows: List[List[str]],
    max_widths: Optional[List[int]] = None,
) -> str:
    """
    Formats data as an ASCII table.
    
    Args:
        headers: Column headers.
        rows: List of rows (each row is a list of strings).
        max_widths: Optional max width per column (truncates with "...").
    
    Returns:
        Formatted table string.
    """
    if not rows:
        return "(No data)"
    
    # Calculate column widths
    num_cols = len(headers)
    if max_widths is None:
        max_widths = [20] * num_cols  # Default max width
    
    col_widths = [min(len(h), max_widths[i]) for i, h in enumerate(headers)]
    
    for row in rows:
        for i, cell in enumerate(row):
            col_widths[i] = max(col_widths[i], min(len(str(cell)), max_widths[i]))
    
    # Build table
    lines = []
    
    # Header
    header_line = " | ".join(h.ljust(col_widths[i]) for i, h in enumerate(headers))
    lines.append(header_line)
    lines.append("-" * len(header_line))
    
    # Rows
    for row in rows:
        truncated_row = [
            (str(cell)[:max_widths[i]-3] + "..." if len(str(cell)) > max_widths[i] else str(cell))
            for i, cell in enumerate(row)
        ]
        row_line = " | ".join(truncated_row[i].ljust(col_widths[i]) for i in range(num_cols))
        lines.append(row_line)
    
    return "\n".join(lines)


def format_json(data: Any, indent: int = 2) -> str:
    """
    Formats data as JSON.
    
    Args:
        data: Data to serialize (must be JSON-serializable).
        indent: Indentation level.
    
    Returns:
        JSON string.
    """
    return json.dumps(data, indent=indent, ensure_ascii=False)


def format_credential_list(credentials: List[Dict[str, Any]], show_passwords: bool = False) -> str:
    """
    Formats a list of credentials as a table.
    
    Args:
        credentials: List of credential dicts.
        show_passwords: If True, include passwords (DANGEROUS, for testing only).
    
    Returns:
        Formatted table string.
    """
    if not credentials:
        return "(No credentials found)"
    
    headers = ["ID", "Service", "Username", "Category", "Tags", "Fav", "Updated"]
    
    rows = []
    for cred in credentials:
        row = [
            str(cred['id']),
            cred['service_name'],
            cred['username'] or '(none)',
            cred['category'],
            cred['tags'] or '(none)',
            "⭐" if cred.get('favorite') else "",
            cred['updated_at'][:10],  # Just date
        ]
        rows.append(row)
    
    return format_table(headers, rows, max_widths=[5, 25, 20, 15, 20, 3, 10])


def format_credential_detail(credential: Dict[str, Any], show_password: bool = False) -> str:
    """
    Formats a single credential in detail.
    
    Args:
        credential: Credential dict.
        show_password: If True, include password (requires explicit reveal).
    
    Returns:
        Formatted detail string.
    """
    lines = []
    lines.append(f"ID:          {credential['id']}")
    lines.append(f"Service:     {credential['service_name']}")
    lines.append(f"Username:    {credential.get('username', '(none)')}")
    lines.append(f"Category:    {credential['category']}")
    lines.append(f"Tags:        {credential.get('tags', '(none)')}")
    lines.append(f"Favorite:    {'Yes ⭐' if credential.get('favorite') else 'No'}")
    lines.append(f"Notes:       {credential.get('notes', '(none)')}")
    lines.append(f"Created:     {credential['created_at']}")
    lines.append(f"Updated:     {credential['updated_at']}")
    
    if show_password:
        password = credential.get('password', '(locked)')
        lines.append(f"Password:    {password}")
    else:
        lines.append(f"Password:    ************ (use --reveal to show)")
    
    return "\n".join(lines)


def truncate(text: str, max_length: int) -> str:
    """Truncates text to max_length with ellipsis."""
    if len(text) <= max_length:
        return text
    return text[:max_length-3] + "..."
