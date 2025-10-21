class MomentumStrategy(BaseStrategy):
    def __init__(self, symbol, window=14):
        super().__init__(symbol)
        self.window = window
        self.prices = []

    def update_price(self, price):
        self.prices.append(price)
        if len(self.prices) > self.window:
            self.prices.pop(0)

    def generate_signal(self):
        if len(self.prices) < self.window:
            return None
        
        momentum = self.prices[-1] - self.prices[-self.window]
        if momentum > 0:
            return "BUY"
        elif momentum < 0:
            return "SELL"
        else:
            return "HOLD"