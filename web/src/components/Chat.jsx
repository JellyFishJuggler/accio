import { useEffect, useRef, useState } from "react";
import { apiRequest, streamChat } from "../api.js";

function money(value) {
  return `Rs ${Number(value || 0).toFixed(0)}`;
}

function asObject(value) {
  return value && typeof value === "object" && !Array.isArray(value) ? value : {};
}

function asText(value, fallback = "") {
  return typeof value === "string" ? value : fallback;
}

function pretty(value) {
  try {
    return JSON.stringify(value ?? {}, null, 2) ?? "";
  } catch {
    return String(value);
  }
}

function renderInline(text) {
  // Minimal safe inline formatting: **bold** and `code`.
  const parts = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  let match;
  let key = 0;
  while ((match = re.exec(text)) !== null) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith("**")) {
      parts.push(<strong key={key++}>{token.slice(2, -2)}</strong>);
    } else {
      parts.push(<code key={key++}>{token.slice(1, -1)}</code>);
    }
    last = match.index + token.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts.length ? parts : text;
}

function MessageText({ text }) {
  const raw = typeof text === "string" ? text.replace(/\r\n/g, "\n").trim() : "";
  if (!raw) return null;
  const blocks = raw.split(/\n{2,}/);
  return (
    <div className="text">
      {blocks.map((block, bi) => {
        const lines = block.split("\n").map((l) => l.trimEnd()).filter((l) => l.trim() !== "");
        if (lines.length === 0) return null;
        const heading = lines[0].match(/^(#{1,3})\s+(.*)$/);
        if (heading) {
          return (
            <div key={bi} className="md-block">
              <div className="md-heading">{renderInline(heading[2])}</div>
              {lines.slice(1).length > 0 && <MessageTextLines lines={lines.slice(1)} />}
            </div>
          );
        }
        return <MessageTextLines key={bi} lines={lines} />;
      })}
    </div>
  );
}

function MessageTextLines({ lines }) {
  const items = [];
  let list = [];
  const flushList = () => {
    if (list.length) {
      items.push(
        <ul key={`ul-${items.length}`} className="md-list">
          {list.map((it, i) => <li key={i}>{renderInline(it)}</li>)}
        </ul>
      );
      list = [];
    }
  };
  for (const line of lines) {
    const m = line.match(/^[-*]\s+(.*)$/);
    if (m) {
      list.push(m[1]);
    } else {
      flushList();
      items.push(<p key={`p-${items.length}`} className="md-p">{renderInline(line)}</p>);
    }
  }
  flushList();
  return <div className="md-block">{items}</div>;
}

function toolLabel(tool) {
  if (tool?.state === "running") return "...";
  return tool?.ok ? "ok" : "blocked";
}

function PreviewCard({ preview, busy, error, onConfirm }) {
  if (!preview || typeof preview !== "object") return null;
  const items = Array.isArray(preview.items) ? preview.items : [];
  const needsHigh = Boolean(preview.needs_high_value_confirmation);
  const hasContent =
    preview.confirmation_id || items.length > 0 || preview.total != null || needsHigh;
  if (!hasContent) return null;
  return (
    <div className="preview-card">
      <h3>{needsHigh ? "Second confirmation needed" : "Confirm your order"}</h3>
      {preview.restaurant_name && <p className="small">{preview.restaurant_name}</p>}
      {items.length > 0 && (
        <ul>
          {items.map((item, index) => (
            <li key={item?.dish_id || index}>
              {asText(item?.name, "Dish")} x{Number(item?.quantity || 0)} — {money(item?.line_total)}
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
        disabled={busy || !preview.confirmation_id}
        onClick={() => onConfirm(needsHigh)}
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
  if (!order || typeof order !== "object") return null;
  return (
    <div className="order-card">
      <h3>Order placed</h3>
      <p className="small">Order id: {asText(order.order_id, "unknown")}</p>
      <p className="small">
        Status: {asText(order.status, "placed")} · Total: {money(order.total)} · ETA:{" "}
        {order.eta_minutes != null ? `${order.eta_minutes} min` : "unknown"}
      </p>
      {order.address && <p className="small">Deliver to: {order.address}</p>}
    </div>
  );
}

function ToolCard({ tool, index }) {
  const entry = asObject(tool);
  const name = asText(entry.name, "tool");
  const argumentsValue = entry.arguments ?? {};
  const hasResult = entry.result !== null && entry.result !== undefined;
  return (
    <details
      key={entry.key || index}
      className={`tool ${entry.state === "done" && !entry.ok ? "tool-error" : ""}`}
    >
      <summary>
        <span className="tool-name">{name}</span>
        <span className="tool-state">{toolLabel(entry)}</span>
      </summary>
      <div className="tool-body">
        <div className="muted small">Arguments</div>
        <pre>{pretty(argumentsValue)}</pre>
        {hasResult && (
          <>
            <div className="muted small">Result</div>
            <pre>{pretty(entry.result)}</pre>
          </>
        )}
      </div>
    </details>
  );
}

export default function Chat({ token, cartRevision = 0, onCartUpdate, onRefreshProfile, onRefreshOrders }) {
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

  useEffect(() => {
    if (cartRevision > 0) {
      setPreview(null);
      setConfirmError("");
    }
  }, [cartRevision]);

  function updateLastAssistant(updater) {
    setMessages((current) => {
      const next = Array.isArray(current) ? [...current] : [];
      for (let index = next.length - 1; index >= 0; index -= 1) {
        if (next[index]?.role === "assistant") {
          next[index] = updater(asObject(next[index]));
          break;
        }
      }
      return next;
    });
  }

  function updateCart(cart) {
    if (cart && typeof cart === "object" && typeof onCartUpdate === "function") {
      onCartUpdate(cart);
    }
  }

  async function send(text) {
    const messageText = String(text ?? input ?? "").trim();
    if (!messageText || streaming) return;
    setInput("");
    setConfirmError("");
    setStreaming(true);
    let previewUpdated = false;
    setMessages((current) => [
      ...current,
      { role: "user", text: messageText, tools: [], error: "" },
      { role: "assistant", text: "", tools: [], error: "", pending: true },
    ]);
    try {
      await streamChat(token, messageText, (event, rawData) => {
        const data = asObject(rawData);
        if (event === "text") {
          const delta = asText(data.delta, "");
          if (!delta) return;
          updateLastAssistant((message) => ({
            ...message,
            text: asText(message.text, "") + delta,
          }));
        } else if (event === "tool_call") {
          updateLastAssistant((message) => {
            const tools = Array.isArray(message.tools) ? message.tools : [];
            return {
              ...message,
              tools: [
                ...tools,
                {
                  key: `${Date.now()}-${Math.random()}`,
                  name: asText(data.name, "tool"),
                  arguments: asObject(data.arguments),
                  state: "running",
                  ok: null,
                  result: null,
                  error: "",
                },
              ],
            };
          });
        } else if (event === "tool_result") {
          const resultName = asText(data.name, "");
          if ((resultName === "add_to_cart" || resultName === "remove_from_cart") && data.ok) {
            previewUpdated = false;
            setPreview(null);
          }
          updateLastAssistant((message) => {
            const tools = Array.isArray(message.tools) ? [...message.tools] : [];
            for (let index = tools.length - 1; index >= 0; index -= 1) {
              const tool = asObject(tools[index]);
              if (asText(tool.name, "") === resultName && tool.state === "running") {
                const errorText = asText(asObject(asObject(data.result).error).message, "");
                tools[index] = {
                  ...tool,
                  state: "done",
                  ok: Boolean(data.ok),
                  result: data.result ?? null,
                  error: errorText,
                };
                break;
              }
            }
            return { ...message, tools };
          });
        } else if (event === "preview") {
          if (!data.confirmation_id && !Array.isArray(data.items) && data.total == null) {
            return;
          }
          previewUpdated = true;
          if (Array.isArray(data.items)) {
            setPreview(data);
          } else {
            setPreview((current) => ({ ...asObject(current), ...data }));
          }
        } else if (event === "cart") {
          updateCart(data.cart);
        } else if (event === "order") {
          if (data.order && typeof data.order === "object") {
            previewUpdated = false;
            setOrder(data.order);
            setPreview(null);
            if (typeof onRefreshOrders === "function") onRefreshOrders();
          }
        } else if (event === "error") {
          previewUpdated = false;
          setPreview(null);
          const messageText =
            asText(data.message, "") || asText(data.code, "") || "Something went wrong.";
          updateLastAssistant((message) => ({ ...message, error: messageText }));
        } else if (event === "done") {
          if (!previewUpdated) setPreview(null);
          updateLastAssistant((message) => ({ ...message, pending: false }));
          if (data.cart) updateCart(data.cart);
        }
      });
    } catch (exc) {
      setPreview(null);
      updateLastAssistant((message) => ({
        ...message,
        error: asText(exc?.message, "Could not send the message."),
        pending: false,
      }));
    } finally {
      updateLastAssistant((message) => ({ ...message, pending: false }));
      setStreaming(false);
      if (typeof onRefreshProfile === "function") onRefreshProfile();
    }
  }

  async function confirm(confirmHigh) {
    if (!preview?.confirmation_id || confirmBusy) return;
    setConfirmBusy(true);
    setConfirmError("");
    try {
      const result = asObject(
        await apiRequest("/api/agent/confirm", {
          method: "POST",
          token,
          body: {
            confirmation_id: preview.confirmation_id,
            confirm_high_value: Boolean(confirmHigh),
          },
        })
      );
      if (result.status === "needs_high_value_confirmation") {
        setPreview((current) => ({
          ...asObject(current),
          ...result,
          needs_high_value_confirmation: true,
        }));
        setMessages((current) => [
          ...current,
          {
            role: "assistant",
            text: asText(result.message, "Please confirm the total above Rs 2000 once more."),
            tools: [],
            error: "",
            pending: false,
          },
        ]);
      } else if (result.status === "placed") {
        const placedOrder = asObject(result.order);
        setPreview(null);
        setOrder(placedOrder);
        setMessages((current) => [
          ...current,
          {
            role: "assistant",
            text: `Order placed. Order id ${asText(placedOrder.order_id, "unknown")}. Total ${money(placedOrder.total)}.`,
            tools: [],
            error: "",
            pending: false,
          },
        ]);
        const cart = await apiRequest("/api/cart", { token });
        updateCart(cart);
        if (typeof onRefreshOrders === "function") onRefreshOrders();
      }
    } catch (exc) {
      setConfirmError(asText(exc?.message, "Could not confirm the order."));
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
        {messages.map((message, index) => {
          const tools = Array.isArray(message?.tools) ? message.tools : [];
          const role = message?.role === "user" ? "user" : "assistant";
          const text = asText(message?.text, "");
          return (
            <div key={index} className={`bubble ${role}`}>
              {tools.length > 0 && (
                <div className="tool-list">
                  {tools.map((tool, toolIndex) => (
                    <ToolCard key={tool?.key || toolIndex} tool={tool} index={toolIndex} />
                  ))}
                </div>
              )}
              {text && <MessageText text={text} />}
              {message?.pending && !text && <div className="muted small">Thinking...</div>}
              {message?.error && <div className="error small">{String(message.error)}</div>}
            </div>
          );
        })}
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
