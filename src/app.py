from config.settings import Settings
from kite.client import KiteClient
from kite.streamer import Streamer
from execution.order_manager import OrderManager
from risk.risk_manager import RiskManager
from strategies.time_breakout import TimeBreakoutStrategy
import logging
import time

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


def main():
    # Load configuration settings
    settings = Settings()

    # Initialize Kite client
    kite_client = KiteClient(api_key=settings.API_KEY, access_token=settings.ACCESS_TOKEN)

    # Initialize order manager and risk manager (kept for future use)
    order_manager = OrderManager(kite_client)
    #risk_manager = RiskManager()

    # Initialize the new time-breakout strategy (uses NIFTY 50 by default)
    time_breakout = TimeBreakoutStrategy(kite_client, symbol="NIFTY FUT")

    # Start the market data streamer (if required by other components)
    #streamer = Streamer(kite_client)
    #streamer.start()

    # Start the strategy (runs background minutely fetch)
    time_breakout.start()

    try:
        # Keep the main thread alive while background threads run
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logger.info("Shutting down...")
    finally:
        time_breakout.stop()
        # If streamer exposes stop, call it here (not implemented in this snippet)
        # streamer.stop()


if __name__ == "__main__":
    main()