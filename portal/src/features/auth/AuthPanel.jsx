import { useState } from "react";

import { apiRequest } from "../../api/client.js";

export default function AuthPanel({ onAuthenticated, onClose, initialEmail }) {
  const [email, setEmail] = useState(initialEmail);
  const [password, setPassword] = useState("");
  const [registerMode, setRegisterMode] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function authenticate(event) {
    event.preventDefault();
    setBusy(true);
    setMessage("");
    try {
      if (registerMode) {
        await apiRequest("/auth/register/", {
          method: "POST",
          body: { email, password },
        });
      }
      const tokens = await apiRequest("/auth/token/", {
        method: "POST",
        body: { email, password },
      });
      sessionStorage.setItem("access", tokens.access);
      sessionStorage.setItem("refresh", tokens.refresh);
      sessionStorage.setItem("email", email);
      onAuthenticated(tokens.access, email);
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="auth-panel" aria-label="Account sign in">
      <div className="section-heading">
        <div>
          <p className="eyebrow">{registerMode ? "JOIN FODIEGYM" : "WELCOME BACK"}</p>
          <h2>{registerMode ? "Create your account" : "Sign in to order"}</h2>
        </div>
        <button className="icon-button" onClick={onClose} aria-label="Close">
          ×
        </button>
      </div>
      <form className="auth-form" onSubmit={authenticate}>
        <label className="field">
          Email
          <input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </label>
        <label className="field">
          Password
          <input
            type="password"
            autoComplete={registerMode ? "new-password" : "current-password"}
            minLength={registerMode ? 12 : undefined}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            required
          />
        </label>
        <div className="auth-actions">
          <button className="button primary" disabled={busy}>
            {busy ? "Please wait…" : registerMode ? "Create account" : "Sign in"}
          </button>
          <button
            type="button"
            className="text-button"
            onClick={() => {
              setRegisterMode((current) => !current);
              setMessage("");
            }}
          >
            {registerMode ? "I already have an account" : "Create an account"}
          </button>
        </div>
        {registerMode && (
          <p className="muted">Use a password with at least 12 characters.</p>
        )}
        {message && <p className="error-text">{message}</p>}
      </form>
    </section>
  );
}
