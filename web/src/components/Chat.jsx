import { useEffect, useRef, useState } from "react";
import { apiRequest, streamChat } from "../api.js";

function money(value) {
  return `Rs ${Number(value || 0).toFixed(0)}`;
}

function toolLabel(tool) {
  if (tool.state === "running") return "...";
  return tool.ok ? "ok" : "blocked";
}

function PreviewCard({ preview, busy, error, onConfirm }) {
  if (!preview) return null;
  const items = preview.items || [];
  const needsHigh = preview.needs_high_value_confirmation;
  return (
    <div className="preview-card">
      <h3>{needsHigh ? "Second confirmation needed" : "Confirm your order"}</h3>
      {preview.restaurant_name && <p className="small">{preview.restaurant_name}</p>}
      {items.length > 0 && (
        <ul>
          {items.map((item) => (
            <li key={item.dish_id}>
              {item.name} x{item.quantity} — {money(item.line_total)}
            </li>
          ))}
        </ul>
      )}
      <p>
        <strong>Total: {money(preview.total)}</strong>
      </p>
      {preview.address && <p className="small">Deliver to: {preview.address}</p>}
      {preview.eta_minutes != null && <p className="small">ETA: {preview.eta_minutes} minutes</p>}
      {needsHigh && (
        <p className="small">
          The total is above Rs 2000. Confirm again to place this exact order.
        </p>
      )}
      {error && <p className="error small">{error}</p>}
      <button
        type="button"
        className="primary"
        disabled={busy}
        onClick={() => onConfirm(Boolean(needsHigh))}
      >
        {busy
          ? "Please wait..."
          : needsHigh
            ? `Yes, confirm ${money(preview.total)}`
            : `Confirm order (${money(preview.total)})`}
      </button>
    </div>
  );
}

function OrderCard({ order }) {
  if (!order) return null;
  return (
    <div className="order-card">
      <h3>Order placed</h3>
      <p className="small">Order id: {order.order_id}</p>
      <p className="small">
        Status: {order.status} · Total: {money(order.total)} · ETA: {order.eta_minutes} min
      </p>
      <p className="small">Deliver to: {order.address}</p>
    </div>
  );
}

export default function Chat({ token, onCartUpdate, onRefreshProfile }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [preview, setPreview] = useState(null);
  const [order, setOrder] = useState(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [confirmError, setConfirmError] = useState("");
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, preview, order]);

  function updateLastAssistant(updater) {
    setMessages((current) => {
      const next = [...current];
      for (let index = next.length - 1; index >= 0; index -= 1) {
        if (next[index].role === "assistant") {
          next[index] = updater(next[index]);
          break;
        }
      }
      return next;
    });
  }

  async function send(text) {
    const messageText = (text ?? input).trim();
    if (!messageText || streaming) return;
    setInput("");
    setConfirmError("");
    setStreaming(true);
    setMessages((current) => [
      ...current,
      { role: "user", text: messageText },
      { role: "assistant", text: "", tools: [], error: "", pending: true },
    ]);
    try {
      await streamChat(token, messageText, (event, data) => {
        if (event === "text") {
          updateLastAssistant((message) => ({
            ...message,
            text: message.text + (data.delta || ""),
          }));
        } else if (event === "tool_call") {
          updateLastAssistant((message) => ({
            ...message,
            tools: [
              ...message.tools,
              {
                key: `${Date.now()}-${Math.random()}`,
                name: data.name,
                arguments: data.arguments || {},
                state: "running",
                ok: null,
                result: null,
                error: "",
              },
            ],
          }));
        } else if (event === "tool_result") {
          updateLastAssistant((message) => {
            const tools = [...message.tools];
            for (let index = tools.length - 1; index >= 0; index -= 1) {
              if (tools[index].name === data.name && tools[index].state === "running") {
                const errorText = data.result?.error?.message || "";
                tools[index] = {
                  ...tools[index],
                  state: "done",
                  ok: data.ok,
                  result: data.result,
                  error: errorText,
                };
                break;
              }
            }
            return { ...message, tools };
          });
        } else if (event === "preview") {
          if (data.items) {
            setPreview(data);
          } else {
            setPreview((current) => ({ ...(current || {}), ...data }));
          }
        } else if (event === "cart") {
          onCartUpdate(data.cart);
        } else if (event === "order") {
          setOrder(data.order);
          setPreview(null);
        } else if (event === "error") {
          updateLastAssistant((message) => ({
            ...message,
            error: data.message || data.code || "Something went wrong.",
          }));
        } else if (event === "done") {
          updateLastAssistant((message) => ({ ...message, pending: false }));
          if (data.cart) onCartUpdate(data.cart);
        }
      });
    } catch (exc) {
      updateLastAssistant((message) => ({ ...message, error: exc.message, pending: false }));
    } finally {
      updateLastAssistant((message) => ({ ...message, pending: false }));
      setStreaming(false);
      onRefreshProfile();
    }
  }

  async function confirm(confirmHigh) {
    if (!preview?.confirmation_id || confirmBusy) return;
    setConfirmBusy(true);
    setConfirmError("");
    try {
      const result = await apiRequest("/api/agent/confirm", {
        method: "POST",
        token,
        body: {
          confirmation_id: preview.confirmation_id,
          confirm_high_value: confirmHigh,
        },
      });
      if (result.status === "needs_high_value_confirmation") {
        setPreview((current) => ({
          ...(current || {}),
          ...result,
          needs_high_value_confirmation: true,
        }));
        setMessages((current) => [
          ...current,
          {
            role: "assistant",
            text: result.message,
            tools: [],
            error: "",
            pending: false,
          },
        ]);
      } else if (result.status === "placed") {
        setPreview(null);
        setOrder(result.order);
        setMessages((current) => [
          ...current,
          {
            role: "assistant",
            text: `Order placed. Order id ${result.order.order_id}. Total ${money(result.order.total)}.`,
            tools: [],
            error: "",
            pending: false,
          },
        ]);
        const cart = await apiRequest("/api/cart", { token });
        onCartUpdate(cart);
      }
    } catch (exc) {
      setConfirmError(exc.message);
    } finally {
      setConfirmBusy(false);
    }
  }

  return (
    <main className="panel chat">
      <div className="chat-scroll">
        <OrderCard order={order} />
        {messages.length === 0 && (
          <div className="welcome">
            <h2>Ask Twiggy Genie for food</h2>
            <p className="muted">Use your city, diet, budget, and allergies. You confirm every order.</p>
            <div className="suggestions">
              <button type="button" onClick={() => send("Veg dinner under 300, not spicy")}>
                Veg dinner under 300
              </button>
              <button type="button" onClick={() => send("Something nice")}>
                Something nice
              </button>
              <button type="button" onClick={() => send("Make it two")}>
                Make it two
              </button>
            </div>
          </div>
        )}
        {messages.map((message, index) => (
          <div key={index} className={`bubble ${message.role}`}>
            {message.tools.length > 0 && (
              <div className="tool-list">
                {message.tools.map((tool) => (
                  <details key={tool.key} className={`tool ${tool.state === "done" && !tool.ok ? "tool-error" : ""}`}>
                    <summary>
                      <span className="tool-name">{tool.name}</span>
                      <span className="tool-state">{toolLabel(tool)}</span>
                    </summary>
                    <div className="tool-body">
                      <div className="muted small">Arguments</div>
                      <pre>{JSON.stringify(tool.arguments, null, 2)}</pre>
                      {tool.result && (
                        <>
                          <div className="muted small">Result</div>
                          <pre>{JSON.stringify(tool.result, null, 2)}</pre>
                        </>
                      )}
                    </div>
                  </details>
                ))}
              </div>
            )}
            {message.text && <div className="text">{message.text}</div>}
            {message.pending && !message.text && <div className="muted small">Thinking...</div>}
            {message.error && <div className="error small">{message.error}</div>}
          </div>
        ))}
        <PreviewCard preview={preview} busy={confirmBusy} error={confirmError} onConfirm={confirm} />
        <div ref={bottomRef} />
      </div>
      <form
        className="chat-input"
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
      >
        <textarea
          rows={2}
          value={input}
          placeholder="Ask for a dish, a swap, or say yes to a preview..."
          onChange={(event) => setInput(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              send();
            }
          }}
        />
        <button type="submit" className="primary" disabled={streaming || !input.trim()}>
          {streaming ? "Streaming..." : "Send"}
        </button>
      </form>
    </main>
  );
}
