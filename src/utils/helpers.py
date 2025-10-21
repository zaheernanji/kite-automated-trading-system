def calculate_moving_average(data, window):
    if len(data) < window:
        return None
    return sum(data[-window:]) / window

def calculate_rsi(data, window=14):
    if len(data) < window:
        return None
    gains = []
    losses = []
    
    for i in range(1, window + 1):
        change = data[-i] - data[-(i + 1)]
        if change > 0:
            gains.append(change)
            losses.append(0)
        else:
            gains.append(0)
            losses.append(-change)
    
    avg_gain = sum(gains) / window
    avg_loss = sum(losses) / window
    
    if avg_loss == 0:
        return 100  # Avoid division by zero
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi

def normalize_data(data):
    min_val = min(data)
    max_val = max(data)
    return [(x - min_val) / (max_val - min_val) for x in data] if max_val != min_val else data

def log_message(message):
    import logging
    logging.basicConfig(level=logging.INFO)
    logging.info(message)