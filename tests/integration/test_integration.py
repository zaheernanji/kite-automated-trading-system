import unittest
from src.kite.client import KiteClient
from src.execution.order_manager import OrderManager
from src.data.datastore import DataStore

class TestKiteIntegration(unittest.TestCase):

    def setUp(self):
        self.kite_client = KiteClient(api_key='your_api_key', access_token='your_access_token')
        self.order_manager = OrderManager(kite_client=self.kite_client)
        self.data_store = DataStore()

    def test_place_order(self):
        order = self.order_manager.place_order(symbol='RELIANCE', quantity=1, order_type='BUY')
        self.assertIsNotNone(order)
        self.assertEqual(order['status'], 'success')

    def test_fetch_market_data(self):
        market_data = self.kite_client.get_market_data('RELIANCE')
        self.assertIn('last_price', market_data)

    def test_data_storage(self):
        self.data_store.save_data('RELIANCE', {'price': 2500})
        data = self.data_store.load_data('RELIANCE')
        self.assertEqual(data['price'], 2500)

if __name__ == '__main__':
    unittest.main()