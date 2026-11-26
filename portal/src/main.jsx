import React from "react";
import { createRoot } from "react-dom/client";

import "./style.css";

function App() {
  return (
    <main>
      <p className="eyebrow">FODIEGYM</p>
      <h1>Your fitness journey, together.</h1>
      <p className="description">
        The member and gym management portal is ready for feature development.
      </p>
      <a href="/api/healthz/">Check API status</a>
    </main>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
