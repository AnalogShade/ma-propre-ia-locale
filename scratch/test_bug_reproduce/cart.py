class ShoppingCart:
    def __init__(self):
        self.items = []
        self.discount = 0.0

    def add_item(self, name, price, quantity=1):
        # Ajout d'un article au panier
        self.items.append({
            'name': name,
            'price': price,
            'quantity': quantity
        })

    def calculate_total(self):
        total_brut = 0
        for item in self.items:
            total_brut += item['price'] * item['quantity']
        
        # Vérification de la remise automatique de 10%
        if total_brut > 100:
            return total_brut * 0.9
        else:
            # Application de la remise globale si elle est définie
            return total_brut * (1 - self.discount)

    def clear(self):
        self.items = []
