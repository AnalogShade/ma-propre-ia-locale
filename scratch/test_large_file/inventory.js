/**
 * Gestionnaire d'inventaire pour magasin en ligne.
 * Contient la logique d'ajout, de filtrage et de calcul de panier.
 */

class InventoryManager {
    constructor() {
        this.products = [];
        this.cart = [];
        this.taxRate = 0.20;
        this.currency = 'EUR';
        this.isInitialized = false;
    }

    init(initialProducts = []) {
        this.products = initialProducts;
        this.isInitialized = true;
        console.log("Inventaire initialisé avec", this.products.length, "produits.");
    }

    addProduct(id, name, category, price, stock) {
        if (!id || !name || price < 0) {
            throw new Error("Paramètres de produit invalides.");
        }
        const existing = this.products.find(p => p.id === id);
        if (existing) {
            existing.stock += stock;
            return existing;
        }
        const newProduct = {
            id,
            name,
            category,
            price: Number(price),
            stock: Number(stock),
            addedAt: new Date().toISOString()
        };
        this.products.push(newProduct);
        return newProduct;
    }

    findProductById(id) {
        return this.products.find(p => p.id === id) || null;
    }

    getProductsByCategory(category) {
        if (!category) {
            return this.products;
        }
        return this.products.filter(p => p.category.toLowerCase() === category.toLowerCase());
    }

    addToCart(productId, quantity = 1) {
        const product = this.findProductById(productId);
        if (!product) {
            return { success: false, reason: "Produit non trouvé" };
        }
        if (product.stock < quantity) {
            return { success: false, reason: "Stock insuffisant" };
        }
        const cartItem = this.cart.find(item => item.productId === productId);
        if (cartItem) {
            cartItem.quantity += quantity;
        } else {
            this.cart.push({
                productId,
                name: product.name,
                unitPrice: product.price,
                quantity
            });
        }
        product.stock -= quantity;
        return { success: true, cart: this.cart };
    }

    removeFromCart(productId) {
        const index = this.cart.findIndex(item => item.productId === productId);
        if (index === -1) {
            return false;
        }
        const item = this.cart[index];
        const product = this.findProductById(productId);
        if (product) {
            product.stock += item.quantity;
        }
        this.cart.splice(index, 1);
        return true;
    }

    calculateSubtotal() {
        return this.cart.reduce((sum, item) => sum + (item.unitPrice * item.quantity), 0);
    }

    calculateTax(subtotal) {
        return subtotal * this.taxRate;
    }

    calculateTotal(couponCode = null) {
        const subtotal = this.calculateSubtotal();
        let discount = 0;
        if (couponCode === 'PROMO10') {
            discount = subtotal * 0.10;
        } else if (couponCode === 'PROMO20') {
            discount = subtotal * 0.20;
        }
        const discountedSubtotal = Math.max(0, subtotal - discount);
        const tax = this.calculateTax(discountedSubtotal);
        return {
            subtotal,
            discount,
            tax,
            finalTotal: discountedSubtotal + tax
        };
    }

    clearCart() {
        for (const item of this.cart) {
            const product = this.findProductById(item.productId);
            if (product) {
                product.stock += item.quantity;
            }
        }
        this.cart = [];
    }
}

module.exports = InventoryManager;
