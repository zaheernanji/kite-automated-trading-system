class RiskManager:
    def __init__(self, max_drawdown, max_position_size):
        self.max_drawdown = max_drawdown
        self.max_position_size = max_position_size
        self.current_drawdown = 0
        self.positions = []

    def assess_risk(self, current_portfolio_value):
        if self.current_drawdown > self.max_drawdown:
            return "Risk limit exceeded: Consider reducing positions."
        return "Risk assessment is within limits."

    def update_drawdown(self, peak_value, current_value):
        self.current_drawdown = (peak_value - current_value) / peak_value

    def add_position(self, position):
        if self.validate_position(position):
            self.positions.append(position)
        else:
            raise ValueError("Position exceeds maximum allowed size.")

    def validate_position(self, position):
        return position.size <= self.max_position_size

    def clear_positions(self):
        self.positions.clear()