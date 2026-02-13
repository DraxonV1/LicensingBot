"""
Main Application Launcher
Runs both Discord Bot and FastAPI server concurrently.
"""

import multiprocessing
import signal
import sys
import time

from terminal_logger import logger
from config import Config


# Configure logging compatibility
logger.remove()
logger.add(sys.stderr, level=Config.LOG_LEVEL)
logger.add(Config.LOGS_DIR / "app.log", level=Config.LOG_LEVEL)


def run_bot():
    """Run the Discord bot in a separate process."""
    try:
        from bot import main as bot_main
        bot_main()
    except KeyboardInterrupt:
        logger.info("Discord bot process stopped by user")
    except Exception as e:
        logger.error(f"Discord bot process error: {e}")
        raise


def run_api():
    """Run the FastAPI server in a separate process."""
    try:
        from api import main as api_main
        api_main()
    except KeyboardInterrupt:
        logger.info("FastAPI server process stopped by user")
    except Exception as e:
        logger.error(f"FastAPI server process error: {e}")
        raise


def signal_handler(signum, frame):
    """Handle shutdown signals gracefully."""
    logger.warning("Shutdown signal received. Stopping all processes.")
    sys.exit(0)


def main():
    """Main function to run both bot and API concurrently."""
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    logger.info("License Management System starting")

    bot_process = multiprocessing.Process(target=run_bot, name="Discord-Bot")
    api_process = multiprocessing.Process(target=run_api, name="FastAPI-Server")

    try:
        logger.info("Starting Discord bot process")
        bot_process.start()
        time.sleep(0.5)
        if bot_process.is_alive():
            logger.success("Started Discord bot process")
        else:
            logger.error("Failed to start Discord bot process")

        logger.info("Starting FastAPI server process")
        api_process.start()
        time.sleep(0.5)
        if api_process.is_alive():
            logger.success("Started FastAPI server process")
        else:
            logger.error("Failed to start FastAPI server process")

        logger.success("All services started successfully")
        logger.info("Discord bot running")
        logger.info(f"API server: http://{Config.API_HOST}:{Config.API_PORT}")
        logger.info(f"API docs: http://{Config.API_HOST}:{Config.API_PORT}/docs")
        logger.info("Press Ctrl+C to stop all services")

        last_bot_restart = 0.0
        last_api_restart = 0.0
        restart_cooldown_seconds = 15.0

        while True:
            time.sleep(1)

            if not bot_process.is_alive():
                now = time.time()
                if now - last_bot_restart >= restart_cooldown_seconds:
                    logger.error("Discord bot process stopped unexpectedly")
                    logger.info("Restarting Discord bot")
                    bot_process = multiprocessing.Process(target=run_bot, name="Discord-Bot")
                    bot_process.start()
                    time.sleep(0.5)
                    if bot_process.is_alive():
                        logger.success("Started Discord bot process")
                    else:
                        logger.error("Failed to start Discord bot process")
                    last_bot_restart = now

            if not api_process.is_alive():
                now = time.time()
                if now - last_api_restart >= restart_cooldown_seconds:
                    logger.error("FastAPI server process stopped unexpectedly")
                    logger.info("Restarting FastAPI server")
                    api_process = multiprocessing.Process(target=run_api, name="FastAPI-Server")
                    api_process.start()
                    time.sleep(0.5)
                    if api_process.is_alive():
                        logger.success("Started FastAPI server process")
                    else:
                        logger.error("Failed to start FastAPI server process")
                    last_api_restart = now

    except KeyboardInterrupt:
        logger.info("Shutdown requested by user")
    except Exception as e:
        logger.critical(f"Fatal error in main process: {e}")
    finally:
        logger.info("Stopping all services")

        if bot_process.is_alive():
            logger.info("Stopping Discord bot")
            bot_process.terminate()
            bot_process.join(timeout=5)
            if bot_process.is_alive():
                logger.warning("Force killing Discord bot")
                bot_process.kill()

        if api_process.is_alive():
            logger.info("Stopping FastAPI server")
            api_process.terminate()
            api_process.join(timeout=5)
            if api_process.is_alive():
                logger.warning("Force killing FastAPI server")
                api_process.kill()

        logger.success("All services stopped successfully")
        logger.info("License Management System stopped")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except Exception as e:
        logger.critical(f"Application crashed: {e}")
        sys.exit(1)
