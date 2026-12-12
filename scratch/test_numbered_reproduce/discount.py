def get_discount(price, customer_type):
    if customer_type == 'VIP':
        return price * 0.20
    elif customer_type == 'REGULAR':
        return price * 0.05
    return 0.0

def process_order(price, customer_type):
    discount = get_discount(price, customer_type)
    final_price = price - discount
    return final_price
