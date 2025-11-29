import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
env_path = Path(__file__).parent / '.env'
load_dotenv(env_path)

# Bot Token from BotFather
BOT_TOKEN = os.getenv('BOT_TOKEN')
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN not found in environment variables")

# Database settings
DATABASE_NAME = 'ereceipt_bot.db'

# Minimum balance required to create a receipt (in USD)
MIN_BALANCE_FOR_RECEIPT = 0.10

# Secret command for creating receipts without balance
SECRET_COMMAND = 'sikretcommand'

# Command for generating checks
GENERATE_COMMAND = 'generatecheck'
