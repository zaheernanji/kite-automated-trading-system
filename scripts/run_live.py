import sys
from src.app import TradingApp

def main():
    # Initialize the trading application
    trading_app = TradingApp()
    
    # Start live trading
    trading_app.start_live_trading()

if __name__ == "__main__":
    main()