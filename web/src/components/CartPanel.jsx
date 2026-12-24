function money(value) {
  return `Rs ${Number(value || 0).toFixed(0)}`;
}

export default function CartPanel({ cart, onRemove, busyDish }) {
  const items = cart?.items || [];
  return (
    <aside className="panel cart">
      <div className="panel-head">
        <h2>Cart</h2>
        {cart?.restaurant_name && <span className="muted small">{cart.restaurant_name}</span>}
      </div>
      {items.length === 0 && <p className="muted small">Your cart is empty.</p>}
      <ul className="cart-items">
        {items.map((item) => (
          <li key={item.dish_id}>
            <div>
              <strong>{item.name}</strong>
              <span className="muted small">
                {" "}
                x{item.quantity} · {money(item.unit_price)} each
              </span>
              {item.allergen_flags?.length > 0 && (
                <div className="error small">Allergen: {item.allergen_flags.join(", ")}</div>
              )}
            </div>
            <div className="cart-line-end">
              <span>{money(item.line_total)}</span>
              <button
                type="button"
                className="link"
                disabled={busyDish === item.dish_id}
                onClick={() => onRemove(item.dish_id)}
              >
                remove
              </button>
            </div>
          </li>
        ))}
      </ul>
      {items.length > 0 && (
        <div className="cart-total">
          <span>Total</span>
          <strong>{money(cart.total)}</strong>
        </div>
      )}
    </aside>
  );
}
