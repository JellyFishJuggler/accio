import { useEffect, useState } from "react";
import { apiRequest } from "./api.js";
import AuthForm from "./components/AuthForm.jsx";
import CartPanel from "./components/CartPanel.jsx";
import OrdersPanel from "./components/OrdersPanel.jsx";
import Chat from "./components/Chat.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import Profile from "./components/Profile.jsx";

const TOKEN_KEY = "twiggy_token";

export default function App() {
  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) || "");
  const [profile, setProfile] = useState(null);
  const [cart, setCart] = useState(null);
  const [orders, setOrders] = useState([]);
  const [loading, setLoading] = useState(Boolean(token));
  const [cartError, setCartError] = useState("");
  const [busyDish, setBusyDish] = useState("");
  const [busyOrder, setBusyOrder] = useState("");
  const [cartRevision, setCartRevision] = useState(0);
  const [chatKey, setChatKey] = useState(0);
  const [resettingChat, setResettingChat] = useState(false);

  async function loadProfile(activeToken) {
    const me = await apiRequest("/api/auth/me", { token: activeToken });
    setProfile(me);
    return me;
  }

  async function loadCart(activeToken) {
    const current = await apiRequest("/api/cart", { token: activeToken });
    setCart(current);
    return current;
  }

  async function loadOrders(activeToken) {
    const result = await apiRequest("/api/orders", { token: activeToken });
    const list = Array.isArray(result?.orders) ? result.orders : [];
    setOrders(list);
    return list;
  }

  useEffect(() => {
    async function newChat() {
    if (resettingChat) return;
    setCartError("");
    setResettingChat(true);
    try {
      await apiRequest("/api/agent/reset", { method: "POST", token });
      setChatKey((k) => k + 1);
    } catch (exc) {
      setCartError(exc.message);
    } finally {
      setResettingChat(false);
    }
  }

  if (!token) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    Promise.all([loadProfile(token), loadCart(token), loadOrders(token)])
      .catch(() => {
        if (!cancelled) {
          localStorage.removeItem(TOKEN_KEY);
          setToken("");
          setProfile(null);
          setCart(null);
          setOrders([]);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token]);

  function handleToken(newToken) {
    localStorage.setItem(TOKEN_KEY, newToken);
    setToken(newToken);
  }

  function logout() {
    localStorage.removeItem(TOKEN_KEY);
    setToken("");
    setProfile(null);
    setCart(null);
    setOrders([]);
  }

  async function removeItem(dishId) {
    setCartError("");
    setBusyDish(dishId);
    try {
      const updated = await apiRequest(`/api/cart/items/${dishId}`, {
        method: "DELETE",
        token,
      });
      setCart(updated);
      setCartRevision((r) => r + 1);
    } catch (exc) {
      setCartError(exc.message);
    } finally {
      setBusyDish("");
    }
  }

  async function cancelOrder(orderId) {
    setCartError("");
    setBusyOrder(orderId);
    try {
      await apiRequest(`/api/orders/${orderId}/cancel`, { method: "POST", token });
      await loadOrders(token);
    } catch (exc) {
      setCartError(exc.message);
    } finally {
      setBusyOrder("");
    }
  }

  async function newChat() {
    if (resettingChat) return;
    setCartError("");
    setResettingChat(true);
    try {
      await apiRequest("/api/agent/reset", { method: "POST", token });
      setChatKey((k) => k + 1);
    } catch (exc) {
      setCartError(exc.message);
    } finally {
      setResettingChat(false);
    }
  }

  if (!token) {
    return <AuthForm onToken={handleToken} />;
  }
  if (loading) {
    return <div className="auth-page">Loading...</div>;
  }

  return (
    <div className="app">
      <header className="topbar">
        <h1>Twiggy Genie</h1>
        <div className="topbar-actions">
          <button
            type="button"
            className="secondary"
            onClick={newChat}
            disabled={resettingChat}
          >
            {resettingChat ? "Resetting..." : "New chat"}
          </button>
          <span className="muted small">{profile?.email}</span>
        </div>
      </header>
      <div className="layout">
        <Profile profile={profile} onLogout={logout} />
        <ErrorBoundary title="Chat hit an error">
          <Chat
            key={`${token}-${chatKey}`}
            token={token}
            cartRevision={cartRevision}
            onCartUpdate={setCart}
            onRefreshProfile={() => loadProfile(token).catch(() => {})}
            onRefreshOrders={() => loadOrders(token).catch(() => {})}
          />
        </ErrorBoundary>
        <div className="side-stack">
          {cartError && <p className="error small">{cartError}</p>}
          <CartPanel cart={cart} onRemove={removeItem} busyDish={busyDish} />
          <OrdersPanel orders={orders} onCancel={cancelOrder} busyOrder={busyOrder} />
        </div>
      </div>
    </div>
  );
}
