import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";

import "./style.css";

const API = "/api/v1";
const money = (amount, currency = "INR") =>
  new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency,
    maximumFractionDigits: 2,
  }).format(Number(amount));

function listFromPage(data) {
  return Array.isArray(data) ? data : data?.results ?? [];
}

function errorMessage(data) {
  if (typeof data?.detail === "string") return data.detail;
  if (data && typeof data === "object") {
    return Object.entries(data)
      .map(([field, messages]) => {
        const text = Array.isArray(messages) ? messages.join(" ") : messages;
        return `${field}: ${text}`;
      })
      .join(" ");
  }
  return "The request could not be completed.";
}

async function request(path, { method = "GET", body, authenticated = false } = {}, retry = true) {
  const headers = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (authenticated && sessionStorage.getItem("access")) {
    headers.Authorization = `Bearer ${sessionStorage.getItem("access")}`;
  }

  const response = await fetch(`${API}${path}`, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (
    response.status === 401 &&
    authenticated &&
    retry &&
    sessionStorage.getItem("refresh")
  ) {
    const refreshResponse = await fetch(`${API}/auth/token/refresh/`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh: sessionStorage.getItem("refresh") }),
    });
    if (refreshResponse.ok) {
      const tokens = await refreshResponse.json();
      sessionStorage.setItem("access", tokens.access);
      if (tokens.refresh) sessionStorage.setItem("refresh", tokens.refresh);
      return request(path, { method, body, authenticated }, false);
    }
    sessionStorage.removeItem("access");
    sessionStorage.removeItem("refresh");
    sessionStorage.removeItem("email");
  }

  const data =
    response.status === 204 ? null : await response.json().catch(() => null);
  if (!response.ok) throw new Error(errorMessage(data));
  return data;
}

function localDateTimeValue(date) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

function MenuCard({ kitchen, item, onAdd }) {
  const [portionId, setPortionId] = useState("");
  const [customizationIds, setCustomizationIds] = useState([]);
  const [quantity, setQuantity] = useState(1);
  const [quote, setQuote] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  const selectionKey = `${portionId}:${[...customizationIds].sort().join(",")}`;

  async function addItem() {
    setBusy(true);
    setMessage("");
    try {
      const payload = {
        customization_ids: customizationIds,
      };
      if (portionId) payload.portion_id = Number(portionId);
      const currentQuote = await request(
        `/nutrition/menu-items/${item.id}/quote/`,
        { method: "POST", body: payload },
      );
      setQuote(currentQuote);
      onAdd({
        key: `${item.id}:${selectionKey}`,
        kitchenId: kitchen.id,
        kitchenName: kitchen.name,
        menuItem: item,
        portionId: portionId ? Number(portionId) : null,
        customizationIds: [...customizationIds],
        quantity,
        quote: currentQuote,
      });
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  function toggleCustomization(id) {
    setCustomizationIds((selected) =>
      selected.includes(id)
        ? selected.filter((selectedId) => selectedId !== id)
        : [...selected, id],
    );
    setQuote(null);
  }

  return (
    <article className="menu-card">
      <div className="menu-card-heading">
        <div>
          <p className="card-kicker">
            {item.category.replaceAll("_", " ")} ·{" "}
            {item.veg_type.replaceAll("_", " ")}
          </p>
          <h3>{item.name}</h3>
        </div>
        <strong className="price">{money(item.base_price, item.currency)}</strong>
      </div>
      {item.description && <p className="muted">{item.description}</p>}
      <p className="dish-meta">
        <span>{item.weight_g} g base serving</span>
        <span>{Math.round(Number(item.nutrition.calories_kcal))} kcal</span>
      </p>
      <details>
        <summary>Nutrition and ingredients</summary>
        <dl className="nutrition-grid">
          <div><dt>Protein</dt><dd>{item.nutrition.protein_g} g</dd></div>
          <div><dt>Carbs</dt><dd>{item.nutrition.carbohydrates_g} g</dd></div>
          <div><dt>Fat</dt><dd>{item.nutrition.fat_g} g</dd></div>
          <div><dt>Fiber</dt><dd>{item.nutrition.fiber_g} g</dd></div>
        </dl>
        <p className="muted">
          Ingredients: {item.ingredients.map((ingredient) => ingredient.name).join(", ")}
        </p>
        <p className="muted">
          Allergens: {item.allergens.length ? item.allergens.join(", ") : "None listed"}
        </p>
      </details>
      {item.portions.length > 0 && (
        <label className="field">
          Serving size
          <select
            value={portionId}
            onChange={(event) => {
              setPortionId(event.target.value);
              setQuote(null);
            }}
          >
            <option value="">Base serving · {item.weight_g} g</option>
            {item.portions.map((portion) => (
              <option value={portion.id} key={portion.id}>
                {portion.name} · ×{portion.multiplier} ·{" "}
                {money(Number(item.base_price) + Number(portion.price_delta), item.currency)}
              </option>
            ))}
          </select>
        </label>
      )}
      {item.customizations.length > 0 && (
        <fieldset className="customizations">
          <legend>Customize</legend>
          {item.customizations.map((option) => (
            <label key={option.id} className="check-row">
              <input
                type="checkbox"
                checked={customizationIds.includes(option.id)}
                onChange={() => toggleCustomization(option.id)}
              />
              <span>
                {option.name}
                {Number(option.price_delta) > 0 &&
                  ` (+${money(option.price_delta, item.currency)})`}
              </span>
            </label>
          ))}
        </fieldset>
      )}
      <div className="card-actions">
        <label className="quantity-field">
          Qty
          <input
            type="number"
            min="1"
            max="99"
            value={quantity}
            onChange={(event) =>
              setQuantity(Math.max(1, Math.min(99, Number(event.target.value) || 1)))
            }
          />
        </label>
        <button className="button primary" onClick={addItem} disabled={busy}>
          {busy ? "Pricing…" : "Add to order"}
        </button>
      </div>
      {quote && (
        <p className="quote-note">
          Server quote: {money(quote.total_price, quote.currency)} · {quote.weight_g} g
        </p>
      )}
      {message && <p className="error-text">{message}</p>}
    </article>
  );
}

function App() {
  const [menuGroups, setMenuGroups] = useState([]);
  const [menuLoading, setMenuLoading] = useState(true);
  const [menuError, setMenuError] = useState("");
  const [cart, setCart] = useState([]);
  const [cartMessage, setCartMessage] = useState("");
  const [accessToken, setAccessToken] = useState(
    () => sessionStorage.getItem("access") ?? "",
  );
  const [email, setEmail] = useState(
    () => sessionStorage.getItem("email") ?? "",
  );
  const [authOpen, setAuthOpen] = useState(false);
  const [registerMode, setRegisterMode] = useState(false);
  const [password, setPassword] = useState("");
  const [authBusy, setAuthBusy] = useState(false);
  const [authMessage, setAuthMessage] = useState("");
  const [orders, setOrders] = useState([]);
  const [address, setAddress] = useState("");
  const [deliveryTime, setDeliveryTime] = useState(() =>
    localDateTimeValue(new Date(Date.now() + 60 * 60 * 1000)),
  );
  const [paymentMethod, setPaymentMethod] = useState("cod");
  const [repeatDays, setRepeatDays] = useState(1);
  const [checkoutBusy, setCheckoutBusy] = useState(false);
  const [notice, setNotice] = useState("");

  const cartTotal = useMemo(
    () =>
      cart.reduce(
        (total, line) =>
          total + Number(line.quote.total_price) * line.quantity,
        0,
      ),
    [cart],
  );
  const activeKitchen = cart[0]?.kitchenName;

  async function loadMenu() {
    setMenuLoading(true);
    setMenuError("");
    try {
      const kitchens = listFromPage(await request("/nutrition/kitchens/"));
      const groups = await Promise.all(
        kitchens.map(async (kitchen) => ({
          kitchen,
          items: listFromPage(
            await request(`/nutrition/kitchens/${kitchen.id}/menu/`),
          ),
        })),
      );
      setMenuGroups(groups.filter((group) => group.items.length > 0));
    } catch (error) {
      setMenuError(error.message);
    } finally {
      setMenuLoading(false);
    }
  }

  async function loadOrders() {
    const data = await request("/orders/", { authenticated: true });
    setOrders(listFromPage(data));
  }

  useEffect(() => {
    loadMenu();
  }, []);

  useEffect(() => {
    if (!accessToken) {
      setOrders([]);
      return;
    }
    loadOrders().catch((error) => setAuthMessage(error.message));
  }, [accessToken]);

  function addToCart(line) {
    if (cart.length > 0 && cart[0].kitchenId !== line.kitchenId) {
      setCartMessage("An order can contain items from one kitchen. Clear the cart to switch.");
      return;
    }
    setCartMessage("");
    setCart((current) => {
      const match = current.find((item) => item.key === line.key);
      if (match) {
        return current.map((item) =>
          item.key === line.key
            ? { ...item, quantity: Math.min(99, item.quantity + line.quantity) }
            : item,
        );
      }
      return [...current, line];
    });
  }

  async function authenticate(event) {
    event.preventDefault();
    setAuthBusy(true);
    setAuthMessage("");
    try {
      if (registerMode) {
        await request("/auth/register/", {
          method: "POST",
          body: { email, password },
        });
      }
      const tokens = await request("/auth/token/", {
        method: "POST",
        body: { email, password },
      });
      sessionStorage.setItem("access", tokens.access);
      sessionStorage.setItem("refresh", tokens.refresh);
      sessionStorage.setItem("email", email);
      setAccessToken(tokens.access);
      setAuthOpen(false);
      setPassword("");
    } catch (error) {
      setAuthMessage(error.message);
    } finally {
      setAuthBusy(false);
    }
  }

  async function logout() {
    try {
      const refresh = sessionStorage.getItem("refresh");
      if (refresh) {
        await request(
          "/auth/logout/",
          { method: "POST", body: { refresh }, authenticated: true },
        );
      }
    } catch {
      setAuthMessage("Session ended locally; server token could not be revoked.");
    } finally {
      sessionStorage.removeItem("access");
      sessionStorage.removeItem("refresh");
      sessionStorage.removeItem("email");
      setAccessToken("");
      setEmail("");
      setOrders([]);
    }
  }

  async function submitOrder(event) {
    event.preventDefault();
    if (!accessToken) {
      setAuthOpen(true);
      setNotice("Sign in to place your order.");
      return;
    }
    if (!cart.length) return;
    setCheckoutBusy(true);
    setNotice("");
    try {
      const createdOrders = await request(
        "/orders/",
        {
          method: "POST",
          authenticated: true,
          body: {
            items: cart.map((line) => ({
              menu_item_id: line.menuItem.id,
              quantity: line.quantity,
              portion_id: line.portionId,
              customization_ids: line.customizationIds,
            })),
            delivery_address: address,
            scheduled_for: new Date(deliveryTime).toISOString(),
            payment_method: paymentMethod,
            repeat_days: Number(repeatDays),
          },
        },
      );
      setCart([]);
      const successMessage =
        paymentMethod === "prepaid"
          ? `${createdOrders.length} order(s) scheduled. Prepaid orders are awaiting payment setup.`
          : `${createdOrders.length} COD order(s) placed for ${activeKitchen}.`;
      setNotice(successMessage);
      try {
        await loadOrders();
      } catch (error) {
        setNotice(`${successMessage} Order history did not refresh: ${error.message}`);
      }
    } catch (error) {
      setNotice(error.message);
    } finally {
      setCheckoutBusy(false);
    }
  }

  async function repeatExistingOrder(order) {
    setNotice("");
    try {
      const created = await request(`/orders/${order.public_id}/repeat/`, {
        method: "POST",
        authenticated: true,
        body: {
          delivery_address: order.delivery_address,
          scheduled_for: new Date(deliveryTime).toISOString(),
          payment_method: paymentMethod,
          repeat_days: Number(repeatDays),
        },
      });
      setNotice(`${created.length} repeat order(s) scheduled.`);
      try {
        await loadOrders();
      } catch (error) {
        setNotice(`Repeat orders were created, but history did not refresh: ${error.message}`);
      }
    } catch (error) {
      setNotice(error.message);
    }
  }

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/">
          <span className="brand-mark">F</span>
          <span>FodieGym</span>
        </a>
        <nav>
          <a href="#menu">Menu</a>
          {accessToken && <a href="#orders">My orders</a>}
        </nav>
        <div className="account-actions">
          {accessToken ? (
            <>
              <span className="account-email">{email}</span>
              <button className="button quiet" onClick={logout}>Sign out</button>
            </>
          ) : (
            <button
              className="button quiet"
              onClick={() => {
                setAuthOpen((open) => !open);
                setAuthMessage("");
              }}
            >
              Sign in
            </button>
          )}
        </div>
      </header>

      <main className="page-content">
        <section className="hero">
          <div>
            <p className="eyebrow">KANPUR · FRESHLY PREPARED</p>
            <h1>Good food.<br /><span>Strong days.</span></h1>
            <p className="description">
              Explore kitchen menus, check nutrition and serving weight, then
              schedule a meal for today or the days ahead.
            </p>
            <a className="button primary hero-button" href="#menu">Explore the menu</a>
          </div>
          <div className="hero-stamp" aria-hidden="true">
            <span>REAL</span><strong>FOOD</strong><span>REAL PROGRESS</span>
          </div>
        </section>

        {authOpen && !accessToken && (
          <section className="auth-panel" aria-label="Account sign in">
            <div className="section-heading">
              <div>
                <p className="eyebrow">{registerMode ? "JOIN FODIEGYM" : "WELCOME BACK"}</p>
                <h2>{registerMode ? "Create your account" : "Sign in to order"}</h2>
              </div>
              <button className="icon-button" onClick={() => setAuthOpen(false)} aria-label="Close">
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
                <button className="button primary" disabled={authBusy}>
                  {authBusy ? "Please wait…" : registerMode ? "Create account" : "Sign in"}
                </button>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => {
                    setRegisterMode((current) => !current);
                    setAuthMessage("");
                  }}
                >
                  {registerMode ? "I already have an account" : "Create an account"}
                </button>
              </div>
              {registerMode && <p className="muted">Use a password with at least 12 characters.</p>}
              {authMessage && <p className="error-text">{authMessage}</p>}
            </form>
          </section>
        )}

        <section id="menu" className="menu-section">
          <div className="section-heading">
            <div>
              <p className="eyebrow">THE KANPUR MENU</p>
              <h2>Choose your next meal</h2>
            </div>
            <span className="section-note">Price and nutrition are calculated from kitchen data.</span>
          </div>
          {menuLoading && <p className="muted">Loading kitchens and menus…</p>}
          {menuError && (
            <div className="notice error-notice">
              {menuError}
              <button className="text-button" onClick={loadMenu}>Try again</button>
            </div>
          )}
          {!menuLoading && !menuError && menuGroups.length === 0 && (
            <div className="empty-state">
              <h3>No published menu yet</h3>
              <p>Active kitchen menus will appear here when their dishes are approved.</p>
            </div>
          )}
          {menuGroups.map(({ kitchen, items }) => (
            <div className="kitchen-section" key={kitchen.id}>
              <div className="kitchen-heading">
                <div>
                  <p className="eyebrow">{kitchen.city}, {kitchen.state}</p>
                  <h3>{kitchen.name}</h3>
                </div>
                <span>{items.length} dishes</span>
              </div>
              <div className="menu-grid">
                {items.map((item) => (
                  <MenuCard key={item.id} kitchen={kitchen} item={item} onAdd={addToCart} />
                ))}
              </div>
            </div>
          ))}
        </section>

        <section className="order-section">
          <div className="section-heading">
            <div>
              <p className="eyebrow">YOUR ORDER</p>
              <h2>Plan your meals</h2>
            </div>
            {cart.length > 0 && (
              <button className="text-button" onClick={() => setCart([])}>Clear cart</button>
            )}
          </div>
          {cartMessage && <p className="error-text">{cartMessage}</p>}
          {cart.length === 0 ? (
            <div className="empty-state compact">
              <p>Your cart is ready when you are. Add dishes from one kitchen to begin.</p>
            </div>
          ) : (
            <div className="checkout-grid">
              <div className="cart-list">
                <p className="cart-kitchen">Ordering from {activeKitchen}</p>
                {cart.map((line) => (
                  <div className="cart-line" key={line.key}>
                    <div>
                      <strong>{line.menuItem.name}</strong>
                      <span>
                        {line.quantity} × {money(line.quote.total_price, line.quote.currency)}
                        {" · "}{line.quote.weight_g} g each
                      </span>
                    </div>
                    <button
                      className="remove-button"
                      onClick={() => setCart((items) => items.filter((item) => item.key !== line.key))}
                      aria-label={`Remove ${line.menuItem.name}`}
                    >
                      Remove
                    </button>
                  </div>
                ))}
                <div className="cart-total">
                  <span>Estimated total</span>
                  <strong>{money(cartTotal)}</strong>
                </div>
                <p className="muted small">
                  The server recalculates prices when the order is submitted. Delivery
                  charges and taxes are not included.
                </p>
              </div>
              <form className="checkout-form" onSubmit={submitOrder}>
                <label className="field">
                  Delivery address
                  <textarea
                    rows="3"
                    maxLength="1000"
                    value={address}
                    onChange={(event) => setAddress(event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  First delivery
                  <input
                    type="datetime-local"
                    value={deliveryTime}
                    onChange={(event) => setDeliveryTime(event.target.value)}
                    required
                  />
                </label>
                <div className="checkout-row">
                  <label className="field">
                    Days
                    <input
                      type="number"
                      min="1"
                      max="30"
                      value={repeatDays}
                      onChange={(event) =>
                        setRepeatDays(Math.max(1, Math.min(30, Number(event.target.value) || 1)))
                      }
                    />
                  </label>
                  <label className="field">
                    Payment
                    <select
                      value={paymentMethod}
                      onChange={(event) => setPaymentMethod(event.target.value)}
                    >
                      <option value="cod">Cash on delivery</option>
                      <option value="prepaid">Prepaid (payment pending)</option>
                    </select>
                  </label>
                </div>
                <p className="muted small">
                  {repeatDays === 1
                    ? "One order will be scheduled."
                    : `One order per consecutive day for ${repeatDays} days.`}
                  {paymentMethod === "prepaid" &&
                    " Online payment is not connected yet; these orders will remain pending."}
                </p>
                <button className="button primary full-button" disabled={checkoutBusy}>
                  {checkoutBusy ? "Placing order…" : !accessToken ? "Sign in to continue" : "Place order"}
                </button>
                {notice && <p className="notice">{notice}</p>}
              </form>
            </div>
          )}
        </section>

        {accessToken && (
          <section id="orders" className="orders-section">
            <div className="section-heading">
              <div>
                <p className="eyebrow">ORDER HISTORY</p>
                <h2>Your orders</h2>
              </div>
              <button className="text-button" onClick={() => loadOrders().catch((error) => setNotice(error.message))}>
                Refresh
              </button>
            </div>
            <div className="repeat-planner">
              <label className="field">
                Next delivery
                <input
                  type="datetime-local"
                  value={deliveryTime}
                  onChange={(event) => setDeliveryTime(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                Consecutive days
                <input
                  type="number"
                  min="1"
                  max="30"
                  value={repeatDays}
                  onChange={(event) =>
                    setRepeatDays(Math.max(1, Math.min(30, Number(event.target.value) || 1)))
                  }
                />
              </label>
              <label className="field">
                Payment for repeat
                <select
                  value={paymentMethod}
                  onChange={(event) => setPaymentMethod(event.target.value)}
                >
                  <option value="cod">Cash on delivery</option>
                  <option value="prepaid">Prepaid (payment pending)</option>
                </select>
              </label>
            </div>
            {!cart.length && notice && <p className="notice order-notice">{notice}</p>}
            {orders.length === 0 ? (
              <div className="empty-state compact">
                <p>Your placed orders will show here.</p>
              </div>
            ) : (
              <div className="orders-list">
                {orders.map((order) => (
                  <article className="order-card" key={order.public_id}>
                    <div className="order-main">
                      <div>
                        <p className="card-kicker">{order.kitchen_name}</p>
                        <h3>{new Date(order.scheduled_for).toLocaleString()}</h3>
                        <p className="muted">
                          {order.items.map((item) => `${item.quantity} × ${item.menu_item_name}`).join(", ")}
                        </p>
                      </div>
                      <div className="order-price">
                        <strong>{money(order.total_price, order.currency)}</strong>
                        <span className={`status-pill status-${order.status}`}>
                          {order.status.replaceAll("_", " ")}
                        </span>
                        <span className="muted small">
                          {order.payment_method === "cod"
                            ? "COD · due on delivery"
                            : "Prepaid · payment pending"}
                        </span>
                      </div>
                    </div>
                    <button
                      className="button secondary"
                      disabled={order.status === "pending_payment" || order.status === "cancelled"}
                      onClick={() => repeatExistingOrder(order)}
                    >
                      Repeat order
                    </button>
                  </article>
                ))}
              </div>
            )}
          </section>
        )}
      </main>

      <footer>
        <span>FodieGym · Kanpur</span>
        <a href="http://localhost:8000/healthz/" target="_blank" rel="noreferrer">
          API status
        </a>
      </footer>
    </div>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
