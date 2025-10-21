import unittest
from src.kite.client import KiteClient

class TestKiteClient(unittest.TestCase):

    def setUp(self):
        self.client = KiteClient(api_key="test_api_key", access_token="test_access_token")

    def test_authentication(self):
        self.assertTrue(self.client.is_authenticated())

    def test_get_market_data(self):
        data = self.client.get_market_data("NSE:RELIANCE")
        self.assertIsNotNone(data)
        self.assertIn("last_price", data)

if __name__ == '__main__':
    unittest.main()