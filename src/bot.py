"""
Discord Bot for License Management System.
Provides slash commands for license creation, validation, and management.
"""

import discord
from discord import app_commands
from discord.ext import commands
from datetime import datetime
from terminal_logger import logger
import asyncio
import io
import sys

from config import Config
from database import db
from utils import (
    parse_duration,
    get_license_status,
    format_datetime,
    create_license_file_content,
    validate_license_key_format
)

# Configure logging
logger.remove()
logger.add(
    sys.stderr,
    format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
    level=Config.LOG_LEVEL
)
logger.add(
    Config.LOGS_DIR / Config.LOG_FILE,
    rotation="10 MB",
    retention="30 days",
    level=Config.LOG_LEVEL
)

class LicenseBot(commands.Bot):
    """Main bot class for license management"""
    
    def __init__(self):
        intents = discord.Intents.default()
        intents.message_content = True
        
        super().__init__(
            command_prefix="!",
            intents=intents,
            help_command=None
        )
    
    async def setup_hook(self):
        """Setup hook called when bot starts"""
        # Sync commands globally or to specific guild
        try:
            if Config.DISCORD_GUILD_ID:
                guild = discord.Object(id=Config.DISCORD_GUILD_ID)
                self.tree.copy_global_to(guild=guild)
                await self.tree.sync(guild=guild)
                logger.info(f"Commands synced to guild {Config.DISCORD_GUILD_ID}")
            else:
                await self.tree.sync()
                logger.info("Commands synced globally")
        except discord.Forbidden as e:
            logger.warning(
                "Guild command sync failed with Missing Access. "
                "Check DISCORD_GUILD_ID and bot server permissions. "
                "Falling back to global command sync."
            )
            try:
                await self.tree.sync()
                logger.info("Global command sync completed")
            except Exception as fallback_error:
                logger.error(f"Global command sync failed: {fallback_error}")
        except Exception as e:
            logger.error(f"Command sync failed: {e}")
    
    async def on_ready(self):
        """Called when bot is ready"""
        logger.success("Bot connected and ready")
        
        # Set bot status
        await self.change_presence(
            activity=discord.Activity(
                type=discord.ActivityType.watching,
                name="License Management"
            )
        )

# Initialize bot
bot = LicenseBot()

# ==================== HELPER FUNCTIONS ====================

def create_embed(
    title: str,
    description: str = None,
    color: discord.Color = discord.Color.blue(),
    fields: list = None
) -> discord.Embed:
    """Create a standardized embed with aesthetic styling"""
    embed = discord.Embed(
        title=title,
        description=description,
        color=color,
        timestamp=datetime.utcnow()
    )
    
    if fields:
        for field in fields:
            embed.add_field(
                name=field.get('name', 'Field'),
                value=field.get('value', 'No value'),
                inline=field.get('inline', False)
            )
    
    return embed

def create_error_embed(error_message: str) -> discord.Embed:
    """Create error embed"""
    return create_embed(
        title="❌ Error",
        description=f"```{error_message}```",
        color=discord.Color.red()
    )

def create_success_embed(success_message: str) -> discord.Embed:
    """Create success embed"""
    return create_embed(
        title="✅ Success",
        description=success_message,
        color=discord.Color.green()
    )

# ==================== SLASH COMMANDS ====================

@bot.tree.command(name="create", description="Create licenses or license groups")
@app_commands.describe(
    type="What to create: 'licensegroup' or 'license'",
    name="Name of the license group",
    group="License group (for creating licenses)",
    amount="Number of licenses to create",
    duration="Duration (e.g., 7d, 30d, 1m, 6m, 1y)"
)
async def create(
    interaction: discord.Interaction,
    type: str,
    name: str = None,
    group: str = None,
    amount: int = None,
    duration: str = None
):
    """Create license groups or licenses"""
    await interaction.response.defer(ephemeral=False)
    
    try:
        if type.lower() == "licensegroup":
            # Create license group
            if not name:
                await interaction.followup.send(
                    embed=create_error_embed("Please provide a group name")
                )
                return
            
            result = await db.create_license_group(name)
            
            if not result['success']:
                if result['error'] == 'Group already exists':
                    embed = create_embed(
                        title="⚠️ Group Already Exists",
                        description=f"License group `{name.upper()}` already exists.",
                        color=discord.Color.orange()
                    )
                else:
                    embed = create_error_embed(result['error'])
                
                await interaction.followup.send(embed=embed)
                return
            
            # Success
            group_data = result['data']
            embed = create_embed(
                title="✅ License Group Created",
                description=f":blueglowingdot: Successfully created license group",
                color=discord.Color.green(),
                fields=[
                    {'name': '📦 Group Name', 'value': f"`{group_data['name']}`", 'inline': True},
                    {'name': '🆔 Group ID', 'value': f"`{group_data['id']}`", 'inline': True},
                    {'name': '📅 Created At', 'value': format_datetime(datetime.fromisoformat(group_data['created_at'])), 'inline': False}
                ]
            )
            
            await interaction.followup.send(embed=embed)
        
        elif type.lower() == "license":
            # Create licenses
            if not all([group, amount, duration]):
                await interaction.followup.send(
                    embed=create_error_embed("Please provide group, amount, and duration")
                )
                return
            
            # Validate amount
            if amount <= 0 or amount > 100:
                await interaction.followup.send(
                    embed=create_error_embed("Amount must be between 1 and 100")
                )
                return
            
            # Parse duration
            duration_days = parse_duration(duration)
            if duration_days is None:
                await interaction.followup.send(
                    embed=create_error_embed("Invalid duration format. Use: 7d, 30d, 1m, 6m, 1y")
                )
                return
            
            # Create licenses
            result = await db.create_licenses(group, amount, duration_days)
            
            if not result['success']:
                await interaction.followup.send(
                    embed=create_error_embed(result['error'])
                )
                return
            
            # Create license file
            file_content = create_license_file_content(result['keys'], duration)
            filename = f"{duration}_licenses.txt"
            
            # Create embed
            embed = create_embed(
                title="✅ Licenses Created",
                description=f":blueglowingdot: Successfully generated **{result['count']}** license keys",
                color=discord.Color.green(),
                fields=[
                    {'name': '📦 License Group', 'value': f"`{result['group']}`", 'inline': True},
                    {'name': '⏰ Duration', 'value': f"`{duration}` ({duration_days} days)", 'inline': True},
                    {'name': '📊 Total Keys', 'value': f"`{result['count']}`", 'inline': True},
                    {'name': '⏳ Expires At', 'value': format_datetime(datetime.fromisoformat(result['expires_at'])), 'inline': False}
                ]
            )
            
            # Send with file attachment from memory (no local file persistence)
            file_buffer = io.BytesIO(file_content.encode("utf-8"))
            file = discord.File(file_buffer, filename=filename)
            await interaction.followup.send(embed=embed, file=file)
        
        else:
            await interaction.followup.send(
                embed=create_error_embed("Invalid type. Use 'licensegroup' or 'license'")
            )
    
    except Exception as e:
        logger.error(f"Error in create command: {e}")
        await interaction.followup.send(
            embed=create_error_embed(f"An error occurred: {str(e)}")
        )

@bot.tree.command(name="delete", description="Delete licenses or license groups")
@app_commands.describe(
    type="What to delete: 'license' or 'licensegroup'",
    key="License key to delete",
    group="License group to delete"
)
async def delete(
    interaction: discord.Interaction,
    type: str,
    key: str = None,
    group: str = None
):
    """Delete licenses or license groups"""
    await interaction.response.defer(ephemeral=False)
    
    try:
        if type.lower() == "license":
            if not key:
                await interaction.followup.send(
                    embed=create_error_embed("Please provide a license key")
                )
                return
            
            result = await db.delete_license(key)
            
            if not result['success']:
                await interaction.followup.send(
                    embed=create_error_embed(result['error'])
                )
                return
            
            embed = create_embed(
                title="✅ License Deleted",
                description=f":blueglowingdot: Successfully deleted license key",
                color=discord.Color.green(),
                fields=[
                    {'name': '🔑 License Key', 'value': f"`{key}`", 'inline': False}
                ]
            )
            
            await interaction.followup.send(embed=embed)
        
        elif type.lower() == "licensegroup":
            if not group:
                await interaction.followup.send(
                    embed=create_error_embed("Please provide a group name")
                )
                return
            
            result = await db.delete_license_group(group)
            
            if not result['success']:
                await interaction.followup.send(
                    embed=create_error_embed(result['error'])
                )
                return
            
            embed = create_embed(
                title="✅ License Group Deleted",
                description=f":blueglowingdot: {result['message']}",
                color=discord.Color.green(),
                fields=[
                    {'name': '📦 Group Name', 'value': f"`{group.upper()}`", 'inline': False}
                ]
            )
            
            await interaction.followup.send(embed=embed)
        
        else:
            await interaction.followup.send(
                embed=create_error_embed("Invalid type. Use 'license' or 'licensegroup'")
            )
    
    except Exception as e:
        logger.error(f"Error in delete command: {e}")
        await interaction.followup.send(
            embed=create_error_embed(f"An error occurred: {str(e)}")
        )

@bot.tree.command(name="check", description="Check license validity and details")
@app_commands.describe(key="License key to check")
async def check_license(interaction: discord.Interaction, key: str):
    """Check license validity"""
    await interaction.response.defer(ephemeral=False)
    
    try:
        # Validate format
        if not validate_license_key_format(key):
            await interaction.followup.send(
                embed=create_error_embed("Invalid license key format")
            )
            return
        
        # Get license from database
        license_data = await db.get_license(key)
        
        if not license_data:
            embed = create_embed(
                title="❌ Invalid License",
                description=":blueglowingdot: This license key does not exist in the database",
                color=discord.Color.red(),
                fields=[
                    {'name': '🔑 License Key', 'value': f"`{key}`", 'inline': False}
                ]
            )
            await interaction.followup.send(embed=embed)
            return
        
        # Get detailed status
        status = get_license_status(license_data)
        
        # Create aesthetic embed based on status
        if status['is_expired']:
            title = "❌ License Expired"
            color = discord.Color.red()
            status_emoji = "🔴"
        else:
            title = "✅ License Valid"
            color = discord.Color.green()
            status_emoji = "🟢"
        
        fields = [
            {'name': f'{status_emoji} Status', 'value': f"`{status['status'].upper()}`", 'inline': True},
            {'name': '⏰ State', 'value': f"`{'EXPIRED' if status['is_expired'] else 'ACTIVE'}`", 'inline': True},
            {'name': '📦 License Group', 'value': f"`{status['group']}`", 'inline': True},
            {'name': '🔑 License Key', 'value': f"`{status['key']}`", 'inline': False},
            {'name': '📅 Created At', 'value': status['created_at'], 'inline': True},
            {'name': '⏳ Expires At', 'value': status['expires_at'], 'inline': True},
            {'name': '⏱️ Time Remaining', 'value': f"`{status['time_remaining']}`", 'inline': True}
        ]
        
        if status['assigned_to']:
            fields.append({
                'name': '👤 Assigned To',
                'value': f"`{status['assigned_to']}`",
                'inline': False
            })
        
        embed = create_embed(
            title=title,
            description=f":blueglowingdot: License information retrieved successfully",
            color=color,
            fields=fields
        )
        
        await interaction.followup.send(embed=embed)
    
    except Exception as e:
        logger.error(f"Error in check_license command: {e}")
        await interaction.followup.send(
            embed=create_error_embed(f"An error occurred: {str(e)}")
        )

@bot.tree.command(name="list", description="List all licenses in a group")
@app_commands.describe(group="License group name")
async def list_licenses(interaction: discord.Interaction, group: str):
    """List all licenses in a group"""
    await interaction.response.defer(ephemeral=False)
    
    try:
        licenses = await db.get_licenses_by_group(group)
        
        if not licenses:
            await interaction.followup.send(
                embed=create_error_embed(f"No licenses found for group '{group.upper()}'")
            )
            return
        
        # Count active and expired
        active_count = 0
        expired_count = 0
        
        license_list = []
        for i, lic in enumerate(licenses[:20], 1):  # Limit to 20 for display
            status = get_license_status(lic)
            status_emoji = "🟢" if not status['is_expired'] else "🔴"
            
            if status['is_expired']:
                expired_count += 1
            else:
                active_count += 1
            
            license_list.append(
                f"{status_emoji} `{lic['key'][:30]}...` - {status['time_remaining']}"
            )
        
        description = "\n".join(license_list)
        if len(licenses) > 20:
            description += f"\n\n*...and {len(licenses) - 20} more licenses*"
        
        embed = create_embed(
            title=f"📋 Licenses in Group: {group.upper()}",
            description=f":blueglowingdot: Showing licenses for this group\n\n{description}",
            color=discord.Color.blue(),
            fields=[
                {'name': '📊 Total Licenses', 'value': f"`{len(licenses)}`", 'inline': True},
                {'name': '🟢 Active', 'value': f"`{active_count}`", 'inline': True},
                {'name': '🔴 Expired', 'value': f"`{expired_count}`", 'inline': True}
            ]
        )
        
        await interaction.followup.send(embed=embed)
    
    except Exception as e:
        logger.error(f"Error in list_licenses command: {e}")
        await interaction.followup.send(
            embed=create_error_embed(f"An error occurred: {str(e)}")
        )

@bot.tree.command(name="extend", description="Extend license expiration")
@app_commands.describe(
    key="License key to extend",
    duration="Additional duration (e.g., 7d, 30d, 1m)"
)
async def extend_license(interaction: discord.Interaction, key: str, duration: str):
    """Extend license expiration"""
    await interaction.response.defer(ephemeral=False)
    
    try:
        # Parse duration
        duration_days = parse_duration(duration)
        if duration_days is None:
            await interaction.followup.send(
                embed=create_error_embed("Invalid duration format. Use: 7d, 30d, 1m, 6m, 1y")
            )
            return
        
        result = await db.extend_license(key, duration_days)
        
        if not result['success']:
            await interaction.followup.send(
                embed=create_error_embed(result['error'])
            )
            return
        
        embed = create_embed(
            title="✅ License Extended",
            description=f":blueglowingdot: {result['message']}",
            color=discord.Color.green(),
            fields=[
                {'name': '🔑 License Key', 'value': f"`{key}`", 'inline': False},
                {'name': '➕ Extended By', 'value': f"`{duration}` ({duration_days} days)", 'inline': True},
                {'name': '⏳ New Expiration', 'value': format_datetime(datetime.fromisoformat(result['new_expiration'])), 'inline': True}
            ]
        )
        
        await interaction.followup.send(embed=embed)
    
    except Exception as e:
        logger.error(f"Error in extend_license command: {e}")
        await interaction.followup.send(
            embed=create_error_embed(f"An error occurred: {str(e)}")
        )

@bot.tree.command(name="assign", description="Assign license to a user/tool")
@app_commands.describe(
    key="License key to assign",
    user="Username or tool identifier"
)
async def assign_license(interaction: discord.Interaction, key: str, user: str):
    """Assign license to user"""
    await interaction.response.defer(ephemeral=False)
    
    try:
        result = await db.assign_license(key, user)
        
        if not result['success']:
            await interaction.followup.send(
                embed=create_error_embed(result['error'])
            )
            return
        
        embed = create_embed(
            title="✅ License Assigned",
            description=f":blueglowingdot: {result['message']}",
            color=discord.Color.green(),
            fields=[
                {'name': '🔑 License Key', 'value': f"`{key}`", 'inline': False},
                {'name': '👤 Assigned To', 'value': f"`{user}`", 'inline': False}
            ]
        )
        
        await interaction.followup.send(embed=embed)
    
    except Exception as e:
        logger.error(f"Error in assign_license command: {e}")
        await interaction.followup.send(
            embed=create_error_embed(f"An error occurred: {str(e)}")
        )

@bot.tree.command(name="botinfo", description="Display bot information and statistics")
async def botinfo(interaction: discord.Interaction):
    """Display bot info and statistics"""
    await interaction.response.defer(ephemeral=False)
    
    try:
        stats = await db.get_statistics()
        
        # Calculate uptime (simplified)
        uptime = datetime.utcnow() - bot.start_time if hasattr(bot, 'start_time') else None
        uptime_str = f"{uptime.days}d {uptime.seconds//3600}h" if uptime else "Unknown"
        
        groups_list = ", ".join([f"`{g}`" for g in stats['groups'][:5]])
        if len(stats['groups']) > 5:
            groups_list += f" *+{len(stats['groups']) - 5} more*"
        
        embed = create_embed(
            title="🤖 License Bot Information",
            description=":blueglowingdot: Professional licensing system for Discord",
            color=discord.Color.blue(),
            fields=[
                {'name': '📊 Total License Groups', 'value': f"`{stats['total_groups']}`", 'inline': True},
                {'name': '🔑 Total Licenses', 'value': f"`{stats['total_licenses']}`", 'inline': True},
                {'name': '⏱️ Uptime', 'value': f"`{uptime_str}`", 'inline': True},
                {'name': '🟢 Active Licenses', 'value': f"`{stats['active_licenses']}`", 'inline': True},
                {'name': '🔴 Expired Licenses', 'value': f"`{stats['expired_licenses']}`", 'inline': True},
                {'name': '💾 Database', 'value': "`Supabase`", 'inline': True},
                {'name': '📦 License Groups', 'value': groups_list if groups_list else "`None`", 'inline': False}
            ]
        )
        
        embed.set_footer(text=f"Bot Version 1.0 | Powered by discord.py")
        
        await interaction.followup.send(embed=embed)
    
    except Exception as e:
        logger.error(f"Error in botinfo command: {e}")
        await interaction.followup.send(
            embed=create_error_embed(f"An error occurred: {str(e)}")
        )

# ==================== BOT STARTUP ====================

def main():
    """Main function to run the bot"""
    try:
        # Store start time
        bot.start_time = datetime.utcnow()
        
        logger.info("Starting bot")
        bot.run(Config.DISCORD_BOT_TOKEN, log_handler=None)
    
    except KeyboardInterrupt:
        logger.info("Bot stopped by user")
    except Exception as e:
        logger.critical(f"Fatal error: {e}")
        raise

if __name__ == "__main__":
    main()
