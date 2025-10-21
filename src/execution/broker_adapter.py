class BrokerAdapter:
    def __init__(self):
        pass

    def connect(self):
        raise NotImplementedError("Connect method must be implemented by subclasses.")

    def place_order(self, order):
        raise NotImplementedError("Place order method must be implemented by subclasses.")

    def cancel_order(self, order_id):
        raise NotImplementedError("Cancel order method must be implemented by subclasses.")

    def get_order_status(self, order_id):
        raise NotImplementedError("Get order status method must be implemented by subclasses.")