def moving_average(data, window):
    """Calculate the moving average of a given data set."""
    if len(data) < window:
        return []
    return [sum(data[i:i + window]) / window for i in range(len(data) - window + 1)]

def exponential_moving_average(data, window):
    """Calculate the exponential moving average of a given data set."""
    if len(data) < window:
        return []
    alpha = 2 / (window + 1)
    ema = [data[0]]  # Start with the first data point
    for price in data[1:]:
        ema.append((price - ema[-1]) * alpha + ema[-1])
    return ema

def rsi(data, window):
    """Calculate the Relative Strength Index (RSI) for a given data set."""
    if len(data) < window:
        return []
    gains = [max(data[i] - data[i - 1], 0) for i in range(1, len(data))]
    losses = [max(data[i - 1] - data[i], 0) for i in range(1, len(data))]
    
    avg_gain = sum(gains[:window]) / window
    avg_loss = sum(losses[:window]) / window
    
    rsi_values = []
    for i in range(window, len(data)):
        gain = gains[i - 1] if i - 1 < len(gains) else 0
        loss = losses[i - 1] if i - 1 < len(losses) else 0
        
        avg_gain = (avg_gain * (window - 1) + gain) / window
        avg_loss = (avg_loss * (window - 1) + loss) / window
        
        rs = avg_gain / avg_loss if avg_loss != 0 else 0
        rsi_values.append(100 - (100 / (1 + rs)))
    
    return [None] * window + rsi_values  # Prepend None for the initial window period

def macd(data, short_window=12, long_window=26, signal_window=9):
    """Calculate the MACD (Moving Average Convergence Divergence) for a given data set."""
    if len(data) < long_window:
        return []
    
    short_ema = exponential_moving_average(data, short_window)
    long_ema = exponential_moving_average(data, long_window)
    
    macd_line = [short - long for short, long in zip(short_ema[long_window - 1:], long_ema)]
    signal_line = exponential_moving_average(macd_line, signal_window)
    
    return macd_line, signal_line

def bollinger_bands(data, window=20, num_std_dev=2):
    """Calculate Bollinger Bands for a given data set."""
    if len(data) < window:
        return [], []
    
    moving_avg = moving_average(data, window)
    std_dev = [num_std_dev * (sum((x - moving_avg[i]) ** 2 for x in data[i:i + window]) / window) ** 0.5
                               for i in range(len(moving_avg))]
    
    upper_band = [avg + std for avg, std in zip(moving_avg, std_dev)]
    lower_band = [avg - std for avg, std in zip(moving_avg, std_dev)]
    
    return upper_band, lower_band