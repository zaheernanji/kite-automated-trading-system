class BaseStrategy:
    def __init__(self, symbol, quantity):
        self.symbol = symbol
        self.quantity = quantity

    def execute(self):
        raise NotImplementedError("Execute method must be implemented by subclasses.")

    def set_parameters(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)

    def get_parameters(self):
        return {
            "symbol": self.symbol,
            "quantity": self.quantity,
        }