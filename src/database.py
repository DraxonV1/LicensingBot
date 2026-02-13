from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any
from supabase import create_client, Client
from terminal_logger import logger
from config import Config
from utils import (
    generate_license_key,
    calculate_expiration,
    is_license_expired,
    sanitize_group_name
)

class Database:
    """Handles all database operations for the licensing system"""

    def __init__(self):
        """Initialize Supabase client"""
        self.client: Client = create_client(
            Config.SUPABASE_URL,
            Config.SUPABASE_KEY
        )
        logger.debug("Supabase client initialized")

    # ==================== LICENSE GROUP OPERATIONS ====================

    async def create_license_group(self, name: str) -> Dict[str, Any]:
        """
        Create a new license group.

        Args:
            name: Name of the license group

        Returns:
            Dictionary with group data or error information
        """
        try:
            sanitized_name = sanitize_group_name(name)

            # Check if group already exists
            existing = self.client.table('license_groups')\
                .select('*')\
                .eq('name', sanitized_name)\
                .execute()

            if existing.data:
                logger.warning(f"License group '{sanitized_name}' already exists")
                return {
                    'success': False,
                    'error': 'Group already exists',
                    'data': existing.data[0]
                }

            # Create new group
            result = self.client.table('license_groups').insert({
                'name': sanitized_name,
                'created_at': datetime.now(timezone.utc).isoformat()
            }).execute()

            logger.info(f"Created license group: {sanitized_name}")
            return {
                'success': True,
                'data': result.data[0]
            }

        except Exception as e:
            logger.error(f"Error creating license group: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def get_license_group(self, name: str) -> Optional[Dict[str, Any]]:
        """
        Get license group by name.

        Args:
            name: Name of the license group

        Returns:
            Group data dictionary or None if not found
        """
        try:
            sanitized_name = sanitize_group_name(name)
            result = self.client.table('license_groups')\
                .select('*')\
                .eq('name', sanitized_name)\
                .execute()

            return result.data[0] if result.data else None

        except Exception as e:
            logger.error(f"Error getting license group: {e}")
            return None

    async def delete_license_group(self, name: str) -> Dict[str, Any]:
        """
        Delete a license group and all associated licenses.

        Args:
            name: Name of the license group

        Returns:
            Dictionary with operation result
        """
        try:
            sanitized_name = sanitize_group_name(name)
            group = await self.get_license_group(sanitized_name)

            if not group:
                return {
                    'success': False,
                    'error': 'Group not found'
                }

            # Delete all licenses in the group first
            self.client.table('licenses')\
                .delete()\
                .eq('group_id', group['id'])\
                .execute()

            # Delete the group
            self.client.table('license_groups')\
                .delete()\
                .eq('id', group['id'])\
                .execute()

            logger.info(f"Deleted license group: {sanitized_name}")
            return {
                'success': True,
                'message': f"Deleted group '{sanitized_name}' and all its licenses"
            }

        except Exception as e:
            logger.error(f"Error deleting license group: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def get_all_license_groups(self) -> List[Dict[str, Any]]:
        """
        Get all license groups.

        Returns:
            List of license group dictionaries
        """
        try:
            result = self.client.table('license_groups')\
                .select('*')\
                .order('created_at', desc=True)\
                .execute()

            return result.data

        except Exception as e:
            logger.error(f"Error getting all license groups: {e}")
            return []

    # ==================== LICENSE OPERATIONS ====================

    async def create_licenses(
        self,
        group_name: str,
        amount: int,
        duration_days: int
    ) -> Dict[str, Any]:
        """
        Create multiple licenses for a group.

        Args:
            group_name: Name of the license group
            amount: Number of licenses to create
            duration_days: Duration in days

        Returns:
            Dictionary with created license keys and metadata
        """
        try:
            sanitized_name = sanitize_group_name(group_name)
            group = await self.get_license_group(sanitized_name)

            if not group:
                # Create group if it doesn't exist
                group_result = await self.create_license_group(sanitized_name)
                if not group_result['success']:
                    return group_result
                group = group_result['data']

            # Generate licenses
            licenses = []
            created_at = datetime.now(timezone.utc)
            expires_at = calculate_expiration(duration_days)

            for _ in range(amount):
                license_key = generate_license_key(sanitized_name)

                license_data = {
                    'key': license_key,
                    'group_id': group['id'],
                    'created_at': created_at.isoformat(),
                    'expires_at': expires_at.isoformat(),
                    'status': 'active',
                    'assigned_to': None
                }

                licenses.append(license_data)

            # Bulk insert licenses
            result = self.client.table('licenses').insert(licenses).execute()

            license_keys = [lic['key'] for lic in result.data]

            logger.info(
                f"Created {amount} licenses for group '{sanitized_name}' "
                f"with {duration_days} days duration"
            )

            return {
                'success': True,
                'keys': license_keys,
                'count': len(license_keys),
                'group': sanitized_name,
                'expires_at': expires_at.isoformat()
            }

        except Exception as e:
            logger.error(f"Error creating licenses: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def get_license(self, key: str) -> Optional[Dict[str, Any]]:
        """
        Get license by key with group information.

        Args:
            key: License key

        Returns:
            License data dictionary with group info or None if not found
        """
        try:
            result = self.client.table('licenses')\
                .select('*, license_groups(name)')\
                .eq('key', key)\
                .execute()

            if not result.data:
                return None

            license_data = result.data[0]
            # Flatten group name
            license_data['group_name'] = license_data['license_groups']['name']
            del license_data['license_groups']

            return license_data

        except Exception as e:
            logger.error(f"Error getting license: {e}")
            return None

    async def delete_license(self, key: str) -> Dict[str, Any]:
        """
        Delete a license by key.

        Args:
            key: License key

        Returns:
            Dictionary with operation result
        """
        try:
            license_data = await self.get_license(key)

            if not license_data:
                return {
                    'success': False,
                    'error': 'License not found'
                }

            self.client.table('licenses')\
                .delete()\
                .eq('key', key)\
                .execute()

            logger.info(f"Deleted license: {key}")
            return {
                'success': True,
                'message': f"License '{key}' deleted successfully"
            }

        except Exception as e:
            logger.error(f"Error deleting license: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def extend_license(self, key: str, additional_days: int) -> Dict[str, Any]:
        """
        Extend license expiration by additional days.

        Args:
            key: License key
            additional_days: Number of days to add

        Returns:
            Dictionary with operation result and new expiration
        """
        try:
            license_data = await self.get_license(key)

            if not license_data:
                return {
                    'success': False,
                    'error': 'License not found'
                }

            # Parse current expiration
            current_expires = datetime.fromisoformat(
                license_data['expires_at'].replace('Z', '+00:00')
            )

            # Calculate new expiration
            new_expires = calculate_expiration(additional_days)
            # If current expiration is in the future, add to it
            if current_expires > datetime.now(timezone.utc):
                new_expires = current_expires + timedelta(days=additional_days)

            # Update license
            self.client.table('licenses')\
                .update({
                    'expires_at': new_expires.isoformat(),
                    'status': 'active'
                })\
                .eq('key', key)\
                .execute()

            logger.info(f"Extended license {key} by {additional_days} days")
            return {
                'success': True,
                'message': f"License extended by {additional_days} days",
                'new_expiration': new_expires.isoformat()
            }

        except Exception as e:
            logger.error(f"Error extending license: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def assign_license(self, key: str, username: str) -> Dict[str, Any]:
        """
        Assign license to a user/tool.

        Args:
            key: License key
            username: Username or tool identifier

        Returns:
            Dictionary with operation result
        """
        try:
            license_data = await self.get_license(key)

            if not license_data:
                return {
                    'success': False,
                    'error': 'License not found'
                }

            self.client.table('licenses')\
                .update({'assigned_to': username})\
                .eq('key', key)\
                .execute()

            logger.info(f"Assigned license {key} to {username}")
            return {
                'success': True,
                'message': f"License assigned to '{username}'"
            }

        except Exception as e:
            logger.error(f"Error assigning license: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    async def get_licenses_by_group(self, group_name: str) -> List[Dict[str, Any]]:
        """
        Get all licenses for a specific group.

        Args:
            group_name: Name of the license group

        Returns:
            List of license dictionaries
        """
        try:
            sanitized_name = sanitize_group_name(group_name)
            group = await self.get_license_group(sanitized_name)

            if not group:
                return []

            result = self.client.table('licenses')\
                .select('*')\
                .eq('group_id', group['id'])\
                .order('created_at', desc=True)\
                .execute()

            licenses = result.data

            # Add group name to each license
            for license_data in licenses:
                license_data['group_name'] = sanitized_name

            return licenses

        except Exception as e:
            logger.error(f"Error getting licenses by group: {e}")
            return []

    async def get_statistics(self) -> Dict[str, Any]:
        """
        Get system-wide statistics.

        Returns:
            Dictionary with various statistics
        """
        try:
            # Get all licenses
            all_licenses = self.client.table('licenses').select('*').execute()
            licenses = all_licenses.data

            # Get all groups
            all_groups = await self.get_all_license_groups()

            # Calculate statistics
            total_licenses = len(licenses)
            active_licenses = 0
            expired_licenses = 0

            for lic in licenses:
                expires_at = datetime.fromisoformat(
                    lic['expires_at'].replace('Z', '+00:00')
                )
                if is_license_expired(expires_at):
                    expired_licenses += 1
                else:
                    active_licenses += 1

            return {
                'total_groups': len(all_groups),
                'total_licenses': total_licenses,
                'active_licenses': active_licenses,
                'expired_licenses': expired_licenses,
                'groups': [g['name'] for g in all_groups]
            }

        except Exception as e:
            logger.error(f"Error getting statistics: {e}")
            return {
                'total_groups': 0,
                'total_licenses': 0,
                'active_licenses': 0,
                'expired_licenses': 0,
                'groups': []
            }

# Global database instance
db = Database()
