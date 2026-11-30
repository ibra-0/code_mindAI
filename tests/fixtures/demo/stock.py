class Inventory:
    """Keeps track of stock by SKU."""

    def __init__(self):
        self.stock = {}

    def reserve_item(self, sku: str, quantity: int) -> bool:
        """Reserve units from stock when the requested quantity is available."""
        if quantity <= 0 or self.stock.get(sku, 0) < quantity:
            return False
        self.stock[sku] -= quantity
        return True
