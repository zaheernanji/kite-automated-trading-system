# This file contains the script to run backtests on trading strategies using historical data.

import pandas as pd
from src.strategies.mean_reversion import MeanReversionStrategy
from src.data.datastore import DataStore
from src.execution.order_manager import OrderManager

def run_backtest(strategy_class, data, initial_capital=100000):
    strategy = strategy_class(data, initial_capital)
    strategy.run()
    return strategy.results

if __name__ == "__main__":
    # Load historical market data
    data_store = DataStore()
    historical_data = data_store.load_historical_data('path/to/historical/data.csv')

    # Run backtest with Mean Reversion Strategy
    results = run_backtest(MeanReversionStrategy, historical_data)

    # Output results
    print("Backtest Results:")
    print(results)