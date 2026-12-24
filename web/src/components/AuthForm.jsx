import { useState } from "react";
import { apiRequest } from "../api.js";

const CITIES = ["Bengaluru", "Mumbai", "Delhi", "Hyderabad", "Chennai", "Pune"];
const DIETS = ["veg", "jain", "eggetarian", "nonveg"];

export default function AuthForm({ onToken }) {
  const [mode, setMode] = useState("login");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    email: "",
    password: "",
    address: "",
    city: "Bengaluru",
    diet: "veg",
    allergens: "",
    default_budget: "",
  });

  function update(field) {
    return (event) => setForm({ ...form, [field]: event.target.value });
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      let result;
      if (mode === "login") {
        result = await apiRequest("/api/auth/login", {
          method: "POST",
          body: { email: form.email, password: form.password },
        });
      } else {
        const allergens = form.allergens
          .split(",")
          .map((item) => item.trim().toLowerCase())
          .filter(Boolean);
        result = await apiRequest("/api/auth/signup", {
          method: "POST",
          body: {
            email: form.email,
            password: form.password,
            address: form.address,
            city: form.city,
            diet: form.diet,
            allergens,
            default_budget: form.default_budget === "" ? null : Number(form.default_budget),
          },
        });
      }
      onToken(result.token);
    } catch (exc) {
      setError(exc.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <div className="auth-card">
        <h1>Twiggy Genie</h1>
        <p className="muted">Food ordering chat for your city.</p>
        <div className="tabs">
          <button
            type="button"
            className={mode === "login" ? "active" : ""}
            onClick={() => setMode("login")}
          >
            Log in
          </button>
          <button
            type="button"
            className={mode === "signup" ? "active" : ""}
            onClick={() => setMode("signup")}
          >
            Sign up
          </button>
        </div>
        <form onSubmit={submit} className="form">
          <label>
            Email
            <input type="email" required value={form.email} onChange={update("email")} />
          </label>
          <label>
            Password
            <input
              type="password"
              required
              minLength={mode === "signup" ? 8 : undefined}
              value={form.password}
              onChange={update("password")}
            />
          </label>
          {mode === "signup" && (
            <>
              <label>
                Delivery address
                <input required value={form.address} onChange={update("address")} />
              </label>
              <div className="row">
                <label>
                  City
                  <select value={form.city} onChange={update("city")}>
                    {CITIES.map((city) => (
                      <option key={city}>{city}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Diet
                  <select value={form.diet} onChange={update("diet")}>
                    {DIETS.map((diet) => (
                      <option key={diet}>{diet}</option>
                    ))}
                  </select>
                </label>
              </div>
              <label>
                Allergens (comma separated)
                <input
                  placeholder="peanut, dairy"
                  value={form.allergens}
                  onChange={update("allergens")}
                />
              </label>
              <label>
                Default budget (Rs)
                <input
                  type="number"
                  min="0"
                  value={form.default_budget}
                  onChange={update("default_budget")}
                />
              </label>
            </>
          )}
          {error && <p className="error">{error}</p>}
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Please wait..." : mode === "login" ? "Log in" : "Create account"}
          </button>
        </form>
      </div>
    </div>
  );
}
