// Small fetch helpers for the REST API and the chat SSE stream.

async function errorMessage(response) {
  try {
    const body = await response.json();
    const detail = body?.detail;
    if (typeof detail === "string") return detail;
    if (detail && detail.message) return detail.message;
    if (body?.error && body.error.message) return body.error.message;
  } catch {
    // Fall through to the generic message.
  }
  return `Request failed (${response.status})`;
}

export async function apiRequest(path, { token, method = "GET", body } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    throw new Error(await errorMessage(response));
  }
  return response.json();
}

export async function streamChat(token, message, onEvent) {
  const response = await fetch("/api/agent/chat", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: JSON.stringify({ message }),
  });
  if (!response.ok || !response.body) {
    throw new Error(await errorMessage(response));
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const handleChunk = (raw) => {
    let event = "message";
    let data = "";
    for (const line of raw.split(/\r?\n/)) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data += line.slice(5).trim();
    }
    if (!data) return;
    try {
      const payload = JSON.parse(data);
      if (payload && typeof payload === "object" && !Array.isArray(payload)) {
        onEvent(event, payload);
      }
    } catch {
      // Ignore one malformed event; keep reading the stream.
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    buffer += value ? decoder.decode(value, { stream: !done }) : decoder.decode();
    let index = buffer.indexOf("\n\n");
    while (index >= 0) {
      const raw = buffer.slice(0, index);
      buffer = buffer.slice(index + 2);
      handleChunk(raw);
      index = buffer.indexOf("\n\n");
    }
    if (done) {
      const tail = buffer.trim();
      if (tail) handleChunk(tail);
      break;
    }
  }
}
