class MeanReversionStrategy:
    def __init__(self, symbol, window, threshold):
        self.symbol = symbol
        self.window = window
        self.threshold = threshold
        self.prices = []

    def add_price(self, price):
        self.prices.append(price)
        if len(self.prices) > self.window:
            self.prices.pop(0)

    def should_buy(self):
        if len(self.prices) < self.window:
            return False
        mean_price = sum(self.prices) / self.window
        return self.prices[-1] < mean_price - self.threshold

    def should_sell(self):
        if len(self.prices) < self.window:
            return False
        mean_price = sum(self.prices) / self.window
        return self.prices[-1] > mean_price + self.threshold

    def get_signal(self):
        if self.should_buy():
            return "BUY"
        elif self.should_sell():
            return "SELL"
        return "HOLD"