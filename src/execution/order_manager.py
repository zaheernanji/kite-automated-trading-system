class OrderManager:
    def __init__(self, broker_adapter):
        self.broker_adapter = broker_adapter

    def place_order(self, order):
        """Place a new order through the broker adapter."""
        response = self.broker_adapter.send_order(order)
        return response

    def modify_order(self, order_id, new_order_details):
        """Modify an existing order."""
        response = self.broker_adapter.update_order(order_id, new_order_details)
        return response

    def cancel_order(self, order_id):
        """Cancel an existing order."""
        response = self.broker_adapter.cancel_order(order_id)
        return response

    def get_order_status(self, order_id):
        """Fetch the status of an existing order."""
        status = self.broker_adapter.get_order_status(order_id)
        return status