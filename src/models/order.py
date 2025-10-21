class Order:
    def __init__(self, symbol, quantity, price, order_type='market', status='pending'):
        self.symbol = symbol
        self.quantity = quantity
        self.price = price
        self.order_type = order_type
        self.status = status

    def execute(self):
        # Logic to execute the order
        self.status = 'executed'

    def cancel(self):
        # Logic to cancel the order
        self.status = 'canceled'

    def __repr__(self):
        return f"Order(symbol={self.symbol}, quantity={self.quantity}, price={self.price}, order_type={self.order_type}, status={self.status})"