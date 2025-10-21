class Position:
    def __init__(self, symbol, entry_price, size):
        self.symbol = symbol
        self.entry_price = entry_price
        self.size = size
        self.current_price = entry_price  # Initialize current price to entry price

    def update_current_price(self, current_price):
        self.current_price = current_price

    def calculate_profit_loss(self):
        return (self.current_price - self.entry_price) * self.size

    def __repr__(self):
        return f"Position(symbol={self.symbol}, entry_price={self.entry_price}, size={self.size}, current_price={self.current_price})"