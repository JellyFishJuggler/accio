function money(value) {
  return `Rs ${Number(value || 0).toFixed(0)}`;
}

export default function CartPanel({ cart, onRemove, busyDish }) {
  const items = Array.isArray(cart?.items) ? cart.items : [];
  return (
    <aside className="panel cart">
      <div className="panel-head">
        <h2>Cart</h2>
        {cart?.restaurant_name && <span className="muted small">{cart.restaurant_name}</span>}
      </div>
      {items.length === 0 && <p className="muted small">Your cart is empty.</p>}
      <ul className="cart-items">
        {items.map((item, index) => {
          const entry = item && typeof item === "object" ? item : {};
          const flags = Array.isArray(entry.allergen_flags) ? entry.allergen_flags : [];
          return (
            <li key={entry.dish_id || index}>
              <div>
                <strong>{typeof entry.name === "string" ? entry.name : "Dish"}</strong>
                <span className="muted small">
                  {" "}
                  x{Number(entry.quantity || 0)} · {money(entry.unit_price)} each
                </span>
                {flags.length > 0 && (
                  <div className="error small">Allergen: {flags.join(", ")}</div>
                )}
              </div>
              <div className="cart-line-end">
                <span>{money(entry.line_total)}</span>
                <button
                  type="button"
                  className="link"
                  disabled={busyDish === entry.dish_id}
                  onClick={() => entry.dish_id && onRemove(entry.dish_id)}
                >
                  remove
                </button>
              </div>
            </li>
          );
        })}
      </ul>
      {items.length > 0 && (
        <div className="cart-total">
          <span>Total</span>
          <strong>{money(cart?.total)}</strong>
        </div>
      )}
    </aside>
  );
}
