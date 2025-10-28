# settings.py

import os
from dataclasses import dataclass
from typing import Optional

@dataclass
class Settings:
    API_KEY: str
    ACCESS_TOKEN: str
    ENV: str = "development"

    def __init__(self) -> None:
        print("Loading settings from environment variables...")
        # try loading a .env if python-dotenv is installed (optional)
        try:
            from dotenv import load_dotenv  # type: ignore
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            #print project root for debugging

            print(f"project root: {project_root}")
            env_path = os.path.join(project_root, ".env")
            if os.path.exists(env_path):
                load_dotenv(env_path)
        
        except Exception as e:
            print(f"Could not load .env: {e}")
            traceback.print_exc()
        pass

        self.API_KEY = os.getenv("API_KEY", "")
        self.ACCESS_TOKEN = os.getenv("ACCESS_TOKEN", "")
        self.ENV = os.getenv("ENV", self.ENV)

        if not self.API_KEY or not self.ACCESS_TOKEN:
            raise RuntimeError(
                "API_KEY and ACCESS_TOKEN must be set in environment or in a .env file. "
                "Create .env from .env.example or export variables."
            )

API_KEY = Settings().API_KEY
ACCESS_TOKEN = Settings().ACCESS_TOKEN
ENVIRONMENT = Settings().ENV

# Trading parameters
TRADING_SYMBOL = "NSE:RELIANCE"
ORDER_QUANTITY = "75"
STOP_LOSS_PERCENTAGE = 1.5
TAKE_PROFIT_PERCENTAGE = 3.0

# Logging settings
LOG_LEVEL = "INFO"
LOG_FILE = "trading_system.log"