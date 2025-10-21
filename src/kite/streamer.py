class Streamer:
    def __init__(self, client):
        self.client = client
        self.subscriptions = []

    def subscribe(self, instruments):
        for instrument in instruments:
            self.subscriptions.append(instrument)
            # Logic to subscribe to the instrument for streaming

    def unsubscribe(self, instruments):
        for instrument in instruments:
            if instrument in self.subscriptions:
                self.subscriptions.remove(instrument)
                # Logic to unsubscribe from the instrument

    def on_ticks(self, ticks):
        # Callback to handle live market data
        for tick in ticks:
            print(f"Received tick: {tick}")

    def start_streaming(self):
        # Logic to start the streaming of market data
        pass

    def stop_streaming(self):
        # Logic to stop the streaming of market data
        pass