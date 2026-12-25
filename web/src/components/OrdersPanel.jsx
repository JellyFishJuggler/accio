function money(value) {
  return `Rs ${Number(value || 0).toFixed(0)}`;
}

function shortId(id) {
  if (typeof id !== "string" || !id) return "unknown";
  return id.length > 10 ? `${id.slice(0, 8)}…` : id;
}

export default function OrdersPanel({ orders, onCancel, busyOrder }) {
  const list = Array.isArray(orders) ? orders : [];
  return (
    <aside className="panel orders">
      <div className="panel-head">
        <h2>Recent orders</h2>
      </div>
      {list.length === 0 && <p className="muted small">No orders yet.</p>}
      <ul className="order-list">
        {list.map((order, index) => {
          const entry = order && typeof order === "object" ? order : {};
          const status = typeof entry.status === "string" ? entry.status : "placed";
          const canCancel = status === "placed" || status === "preparing";
          return (
            <li key={entry.order_id || index} className="order-row">
              <div>
                <strong>{typeof entry.restaurant_name === "string" ? entry.restaurant_name : "Restaurant"}</strong>
                <div className="muted small">
                  #{shortId(entry.order_id)} · {status} · {money(entry.total)}
                </div>
                <div className="muted small">ETA: {entry.eta_minutes != null ? `${entry.eta_minutes} min` : "n/a"}</div>
              </div>
              {canCancel && (
                <button
                  type="button"
                  className="link"
                  disabled={busyOrder === entry.order_id}
                  onClick={() => entry.order_id && onCancel(entry.order_id)}
                >
                  {busyOrder === entry.order_id ? "..." : "Cancel"}
                </button>
              )}
            </li>
          );
        })}
      </ul>
    </aside>
  );
}
