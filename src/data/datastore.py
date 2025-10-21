class DataStore:
    def __init__(self, storage_path):
        self.storage_path = storage_path
        self.data = {}

    def load_data(self):
        """Load data from the storage path."""
        try:
            with open(self.storage_path, 'r') as file:
                self.data = json.load(file)
        except FileNotFoundError:
            self.data = {}
        except json.JSONDecodeError:
            self.data = {}

    def save_data(self):
        """Save data to the storage path."""
        with open(self.storage_path, 'w') as file:
            json.dump(self.data, file)

    def get_data(self, key):
        """Retrieve data by key."""
        return self.data.get(key)

    def set_data(self, key, value):
        """Set data by key."""
        self.data[key] = value
        self.save_data()