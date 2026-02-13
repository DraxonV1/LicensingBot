"""
Utility functions for license generation, validation, and formatting.
"""

import random
import string
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
from terminal_logger import logger
from config import Config

def generate_license_key(group_name: str) -> str:
    """
    Generate a unique license key in the format:
    OP-{GROUPNAME}-TI-{RandomString}-C
    """
    random_string = ''.join(
        random.choices(
            string.ascii_uppercase + string.digits,
            k=Config.LICENSE_KEY_LENGTH
        )
    )
    license_key = f"{Config.LICENSE_PREFIX}-{group_name.upper()}-TI-{random_string}-{Config.LICENSE_SUFFIX}"
    logger.info(f"Generated license key for group '{group_name}': {license_key}")
    return license_key


def parse_duration(duration_str: str) -> Optional[int]:
    """Parse duration string into days."""
    duration_str = duration_str.lower().strip()
    try:
        if duration_str.endswith('d'):
            return int(duration_str[:-1])
        elif duration_str.endswith('m'):
            return int(duration_str[:-1]) * 30
        elif duration_str.endswith('y'):
            return int(duration_str[:-1]) * 365
        else:
            return int(duration_str)
    except ValueError:
        logger.error(f"Invalid duration format: {duration_str}")
        return None


def calculate_expiration(duration_days: int) -> datetime:
    """Calculate expiration datetime (UTC-aware)."""
    return datetime.now(timezone.utc) + timedelta(days=duration_days)


def format_time_remaining(expires_at: datetime) -> str:
    """Format remaining time until expiration."""
    now = datetime.now(timezone.utc)

    # Ensure expires_at is aware
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    if expires_at <= now:
        return "Expired"

    delta = expires_at - now
    days = delta.days
    hours = delta.seconds // 3600
    minutes = (delta.seconds % 3600) // 60

    parts = []
    if days > 0:
        parts.append(f"{days} day{'s' if days != 1 else ''}")
    if hours > 0:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes > 0 and days == 0:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")

    return ", ".join(parts) if parts else "Less than a minute"


def format_datetime(dt: datetime) -> str:
    """Format datetime in a readable UTC format."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")


def is_license_expired(expires_at: datetime) -> bool:
    """Check if license is expired."""
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) >= expires_at


def validate_license_key_format(key: str) -> bool:
    """Validate license key format."""
    parts = key.split('-')
    if len(parts) != 5:
        return False
    if parts[0] != Config.LICENSE_PREFIX:
        return False
    if parts[2] != "TI":
        return False
    if parts[4] != Config.LICENSE_SUFFIX:
        return False
    return True


def create_license_file_content(licenses: list, duration: str) -> str:
    """Create license file content."""
    header = f"""
{'='*60}
    LICENSE KEYS - {duration.upper()} DURATION
{'='*60}
Generated: {format_datetime(datetime.now(timezone.utc))}
Total Keys: {len(licenses)}
{'='*60}

"""
    keys_section = "\n".join(licenses)
    footer = f"""

{'='*60}
    END OF LICENSE KEYS
{'='*60}
"""
    return header + keys_section + footer


def get_license_status(license_data: Dict[str, Any]) -> Dict[str, Any]:
    """Get detailed status information for a license."""
    expires_at = license_data.get('expires_at')
    if isinstance(expires_at, str):
        expires_at = datetime.fromisoformat(expires_at.replace('Z', '+00:00'))
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)

    created_at = license_data.get('created_at')
    if isinstance(created_at, str):
        created_at = datetime.fromisoformat(created_at.replace('Z', '+00:00'))
    if created_at and created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    is_expired = is_license_expired(expires_at)

    return {
        'key': license_data.get('key'),
        'group': license_data.get('group_name'),
        'status': 'invalid' if is_expired else 'valid',
        'is_expired': is_expired,
        'created_at': format_datetime(created_at),
        'expires_at': format_datetime(expires_at),
        'time_remaining': format_time_remaining(expires_at),
        'assigned_to': license_data.get('assigned_to'),
    }


def sanitize_group_name(name: str) -> str:
    """Sanitize group name for use in license keys and database."""
    sanitized = ''.join(c for c in name if c.isalnum() or c == '_')
    return sanitized.upper()
