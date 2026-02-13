"""
Configuration module for the licensing system.
Loads all environment variables and provides configuration settings.
"""

import os
from dotenv import load_dotenv
from pathlib import Path

# Load environment variables from .env file
load_dotenv()

class Config:
    """Configuration class containing all system settings"""
    
    # Discord Bot Configuration
    DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN")
    DISCORD_GUILD_ID = int(os.getenv("DISCORD_GUILD_ID", 0))
    
    # Supabase Configuration
    SUPABASE_URL = os.getenv("SUPABASE_URL")
    SUPABASE_KEY = os.getenv("SUPABASE_KEY")
    
    # API Configuration
    API_HOST = os.getenv("API_HOST", "0.0.0.0")
    API_PORT = int(os.getenv("API_PORT", 8000))
    API_SECRET_KEY = os.getenv("API_SECRET_KEY", "change-this-secret-key")
    API_KEY_HEADER_NAME = os.getenv("API_KEY_HEADER_NAME", "X-API-Key")
    API_ALLOWED_ORIGINS = [
        origin.strip() for origin in os.getenv("API_ALLOWED_ORIGINS", "").split(",")
        if origin.strip()
    ]
    API_ALLOWED_HOSTS = [
        host.strip() for host in os.getenv("API_ALLOWED_HOSTS", "").split(",")
        if host.strip()
    ]
    
    # Rate Limiting
    RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "true").lower() == "true"
    RATE_LIMIT_PER_MINUTE = int(os.getenv("RATE_LIMIT_PER_MINUTE", 60))
    
    # Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
    LOG_FILE = os.getenv("LOG_FILE", "licensing_system.log")
    
    # License Configuration
    LICENSE_KEY_LENGTH = 10  # Length of random string in license key
    LICENSE_PREFIX = "OP"
    LICENSE_SUFFIX = "C"
    
    # Directories
    BASE_DIR = Path(__file__).parent
    LOGS_DIR = BASE_DIR / "logs"
    
    @classmethod
    def validate(cls):
        """Validate that all required configuration is present"""
        required_vars = [
            ("DISCORD_BOT_TOKEN", cls.DISCORD_BOT_TOKEN),
            ("SUPABASE_URL", cls.SUPABASE_URL),
            ("SUPABASE_KEY", cls.SUPABASE_KEY),
            ("API_SECRET_KEY", cls.API_SECRET_KEY),
        ]
        
        missing = [var_name for var_name, value in required_vars if not value]
        
        if missing:
            raise ValueError(
                f"Missing required environment variables: {', '.join(missing)}\n"
                "Please check your .env file."
            )

        if cls.API_SECRET_KEY == "change-this-secret-key":
            raise ValueError(
                "API_SECRET_KEY is using an insecure default value. "
                "Set a strong key in your .env file."
            )
    
    @classmethod
    def setup_directories(cls):
        """Create necessary directories if they don't exist"""
        cls.LOGS_DIR.mkdir(exist_ok=True)

# Validate configuration on import
Config.validate()
Config.setup_directories()
