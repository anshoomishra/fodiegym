import { useEffect, useMemo, useRef, useState } from "react";

import { apiRequest, listFromPage } from "./api/client.js";
import AuthPanel from "./features/auth/AuthPanel.jsx";
import MenuSection from "./features/menu/MenuSection.jsx";
import CartCheckout from "./features/orders/CartCheckout.jsx";
import OrderHistory from "./features/orders/OrderHistory.jsx";
import { formatMoney, localDateTimeValue } from "./utils/format.js";

function cartLineFromApi(item) {
  return {
    id: item.id,
    key: `${item.menu_item_id}:${item.portion_id ?? "base"}`,
    kitchenId: item.kitchen_id,
    kitchenName: item.kitchen_name,
    menuItem: {
      id: item.menu_item_id,
      name: item.menu_item_name,
      currency: item.currency,
    },
    portionId: item.portion_id,
    quantity: item.quantity,
    available: item.available,
    quote: item.available
      ? {
          total_price: item.unit_price,
          currency: item.currency,
          weight_g: item.unit_weight_g,
          weight_is_estimated: item.weight_is_estimated,
        }
      : null,
  };
}

function orderItems(cart) {
  return cart.map((line) => ({
    menu_item_id: line.menuItem.id,
    quantity: line.quantity,
    portion_id: line.portionId,
  }));
}

export default function App() {
  const [menuGroups, setMenuGroups] = useState([]);
  const [menuLoading, setMenuLoading] = useState(true);
  const [menuError, setMenuError] = useState("");
  const [cart, setCart] = useState([]);
  const [cartSummary, setCartSummary] = useState(null);
  const [cartMessage, setCartMessage] = useState("");
  const [accessToken, setAccessToken] = useState(
    () => sessionStorage.getItem("access") ?? "",
  );
  const [email, setEmail] = useState(() => sessionStorage.getItem("email") ?? "");
  const [authOpen, setAuthOpen] = useState(false);
  const [orders, setOrders] = useState([]);
  const [address, setAddress] = useState("");
  const [scheduledFor, setScheduledFor] = useState(() =>
    localDateTimeValue(new Date(Date.now() + 60 * 60 * 1000)),
  );
  const [paymentMethod, setPaymentMethod] = useState("cod");
  const [repeatDays, setRepeatDays] = useState(1);
  const [checkoutPreview, setCheckoutPreview] = useState(null);
  const [repeatPreview, setRepeatPreview] = useState(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewingOrderId, setPreviewingOrderId] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [confirmingRepeat, setConfirmingRepeat] = useState(false);
  const [cancellingOrderId, setCancellingOrderId] = useState("");
  const [notice, setNotice] = useState("");
  const hydratedTokens = useRef(new Set());

  const cartSubtotal = useMemo(
    () =>
      cart.reduce(
        (total, line) =>
          total + Number(line.quote?.total_price ?? 0) * line.quantity,
        0,
      ),
    [cart],
  );
  const activeKitchen = cart[0]?.kitchenName;

  async function loadMenu() {
    setMenuLoading(true);
    setMenuError("");
    try {
      const kitchens = listFromPage(await apiRequest("/nutrition/kitchens/"));
      const groups = await Promise.all(
        kitchens.map(async (kitchen) => ({
          kitchen,
          items: listFromPage(
            await apiRequest(`/nutrition/kitchens/${kitchen.id}/menu/`),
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
    setOrders(listFromPage(await apiRequest("/orders/", { authenticated: true })));
  }

  function applyCartResponse(data) {
    setCart(data.items.map(cartLineFromApi));
    setCartSummary(data);
  }

  async function loadCart() {
    const data = await apiRequest("/orders/cart/", { authenticated: true });
    applyCartResponse(data);
    return data;
  }

  useEffect(() => {
    loadMenu();
  }, []);

  useEffect(() => {
    if (!accessToken) {
      setOrders([]);
      setCart([]);
      setCartSummary(null);
      return;
    }
    if (hydratedTokens.current.has(accessToken)) return;
    hydratedTokens.current.add(accessToken);

    async function hydrateAccount() {
      const guestItems = cart;
      const savedCart = await apiRequest("/orders/cart/", {
        authenticated: true,
      });
      if (guestItems.length > 0) {
        const kitchenIds = new Set(guestItems.map((line) => line.kitchenId));
        if (kitchenIds.size > 1) {
          setNotice("Your guest cart has items from multiple kitchens; clear it and add items from one kitchen.");
        } else if (
          savedCart.items.length > 0 &&
          savedCart.items[0].kitchen_id !== guestItems[0].kitchenId
        ) {
          applyCartResponse(savedCart);
          setNotice("Your saved cart was restored. Guest items from a different kitchen were not merged.");
        } else {
          for (const guestItem of guestItems) {
            const existing = savedCart.items.find(
              (item) =>
                item.menu_item_id === guestItem.menuItem.id &&
                item.portion_id === guestItem.portionId,
            );
            await apiRequest("/orders/cart/items/", {
              method: "POST",
              authenticated: true,
              body: {
                menu_item_id: guestItem.menuItem.id,
                portion_id: guestItem.portionId,
                quantity: Math.min(
                  99,
                  guestItem.quantity + (existing?.quantity ?? 0),
                ),
              },
            });
          }
          await loadCart();
        }
      } else {
        applyCartResponse(savedCart);
      }
      await loadOrders();
    }

    hydrateAccount().catch((error) => setNotice(error.message));
  }, [accessToken]);

  async function addToCart(line) {
    if (cart.length > 0 && cart[0].kitchenId !== line.kitchenId) {
      setCartMessage("An order can contain items from one kitchen. Clear the cart to switch.");
      return;
    }
    setCartMessage("");
    setCheckoutPreview(null);
    const existing = cart.find((item) => item.key === line.key);
    const quantity = Math.min(99, (existing?.quantity ?? 0) + line.quantity);

    if (accessToken) {
      try {
        const response = await apiRequest("/orders/cart/items/", {
          method: "POST",
          authenticated: true,
          body: {
            menu_item_id: line.menuItem.id,
            portion_id: line.portionId,
            quantity,
          },
        });
        applyCartResponse(response);
      } catch (error) {
        setCartMessage(error.message);
      }
      return;
    }

    setCart((current) => {
      const match = current.find((item) => item.key === line.key);
      if (match) {
        return current.map((item) =>
          item.key === line.key ? { ...item, quantity } : item,
        );
      }
      return [...current, { ...line, quantity, available: true }];
    });
  }

  async function changeQuantity(line, quantity) {
    const nextQuantity = Math.max(1, Math.min(99, Number(quantity) || 1));
    setCheckoutPreview(null);
    if (accessToken && line.id) {
      try {
        const response = await apiRequest(`/orders/cart/items/${line.id}/`, {
          method: "PATCH",
          authenticated: true,
          body: { quantity: nextQuantity },
        });
        applyCartResponse(response);
      } catch (error) {
        setCartMessage(error.message);
      }
      return;
    }
    setCart((current) =>
      current.map((item) =>
        item.key === line.key ? { ...item, quantity: nextQuantity } : item,
      ),
    );
  }

  async function removeFromCart(line) {
    setCheckoutPreview(null);
    if (accessToken && line.id) {
      try {
        await apiRequest(`/orders/cart/items/${line.id}/`, {
          method: "DELETE",
          authenticated: true,
        });
        await loadCart();
      } catch (error) {
        setCartMessage(error.message);
      }
      return;
    }
    setCart((current) => current.filter((item) => item.key !== line.key));
  }

  async function clearCart() {
    setCheckoutPreview(null);
    if (accessToken) {
      try {
        await apiRequest("/orders/cart/", {
          method: "DELETE",
          authenticated: true,
        });
        await loadCart();
      } catch (error) {
        setCartMessage(error.message);
      }
      return;
    }
    setCart([]);
  }

  function setDays(value) {
    setRepeatDays(Math.max(1, Math.min(30, Number(value) || 1)));
    setCheckoutPreview(null);
    setRepeatPreview(null);
  }

  async function logout() {
    try {
      const refresh = sessionStorage.getItem("refresh");
      if (refresh) {
        await apiRequest(
          "/auth/logout/",
          { method: "POST", body: { refresh }, authenticated: true },
        );
      }
    } catch {
      setNotice("Session ended locally; server token could not be revoked.");
    } finally {
      sessionStorage.removeItem("access");
      sessionStorage.removeItem("refresh");
      sessionStorage.removeItem("email");
      setAccessToken("");
      setEmail("");
      setCheckoutPreview(null);
      setRepeatPreview(null);
    }
  }

  async function reviewNewOrder(event) {
    event.preventDefault();
    if (!accessToken) {
      setAuthOpen(true);
      setNotice("Sign in to save your cart and review the current bill.");
      return;
    }
    setPreviewBusy(true);
    setNotice("");
    try {
      const preview = await apiRequest("/orders/preview/", {
        method: "POST",
        authenticated: true,
        body: {
          items: orderItems(cart),
          repeat_days: repeatDays,
        },
      });
      setCheckoutPreview(preview);
    } catch (error) {
      setNotice(error.message);
    } finally {
      setPreviewBusy(false);
    }
  }

  async function confirmNewOrder() {
    if (!checkoutPreview) return;
    setConfirming(true);
    setNotice("");
    try {
      const createdOrders = await apiRequest("/orders/", {
        method: "POST",
        authenticated: true,
        body: {
          items: orderItems(cart),
          delivery_address: address,
          scheduled_for: new Date(scheduledFor).toISOString(),
          payment_method: paymentMethod,
          repeat_days: repeatDays,
          expected_total: checkoutPreview.total_price,
        },
      });
      await apiRequest("/orders/cart/", {
        method: "DELETE",
        authenticated: true,
      });
      applyCartResponse(await apiRequest("/orders/cart/", { authenticated: true }));
      setCheckoutPreview(null);
      const successMessage =
        paymentMethod === "prepaid"
          ? `${createdOrders.length} order(s) placed for ${formatMoney(checkoutPreview.schedule_total, checkoutPreview.currency)}. Prepaid orders remain pending until payment is verified.`
          : `${createdOrders.length} COD order(s) placed for ${formatMoney(checkoutPreview.schedule_total, checkoutPreview.currency)}. Cancel within 5 minutes or the orders will be confirmed.`;
      setNotice(successMessage);
      await loadOrders();
    } catch (error) {
      setNotice(error.message);
      if (error.message.includes("bill changed")) setCheckoutPreview(null);
    } finally {
      setConfirming(false);
    }
  }

  async function reviewRepeatOrder(order) {
    setPreviewingOrderId(order.public_id);
    setRepeatPreview(null);
    setNotice("");
    try {
      const bill = await apiRequest(
        `/orders/${order.public_id}/repeat-preview/`,
        {
          method: "POST",
          authenticated: true,
          body: { repeat_days: repeatDays },
        },
      );
      setRepeatPreview({ order, bill });
    } catch (error) {
      setNotice(error.message);
    } finally {
      setPreviewingOrderId("");
    }
  }

  async function confirmRepeatOrder(order) {
    if (!repeatPreview) return;
    setConfirmingRepeat(true);
    setNotice("");
    try {
      const created = await apiRequest(`/orders/${order.public_id}/repeat/`, {
        method: "POST",
        authenticated: true,
        body: {
          delivery_address: order.delivery_address,
          scheduled_for: new Date(scheduledFor).toISOString(),
          payment_method: paymentMethod,
          repeat_days: repeatDays,
          expected_total: repeatPreview.bill.total_price,
        },
      });
      const successMessage =
        paymentMethod === "prepaid"
          ? `${created.length} repeat order(s) placed; prepaid payment remains pending.`
          : `${created.length} repeat COD order(s) placed. Cancel within 5 minutes or they will be confirmed.`;
      setRepeatPreview(null);
      setNotice(successMessage);
      await loadOrders();
    } catch (error) {
      setNotice(error.message);
      if (error.message.includes("bill changed")) setRepeatPreview(null);
    } finally {
      setConfirmingRepeat(false);
    }
  }

  async function cancelOrder(order) {
    setCancellingOrderId(order.public_id);
    setNotice("");
    try {
      await apiRequest(`/orders/${order.public_id}/cancel/`, {
        method: "POST",
        authenticated: true,
      });
      await loadOrders();
      setNotice("Order cancelled.");
    } catch (error) {
      setNotice(error.message);
      try {
        await loadOrders();
      } catch (refreshError) {
        setNotice(`${error.message} Order status could not be refreshed: ${refreshError.message}`);
      }
    } finally {
      setCancellingOrderId("");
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
                setNotice("");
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
              Explore fixed meals with verified nutrition and serving weight,
              then schedule meals for today or the days ahead.
            </p>
            <a className="button primary hero-button" href="#menu">Explore the menu</a>
          </div>
          <div className="hero-stamp" aria-hidden="true">
            <span>REAL</span><strong>FOOD</strong><span>REAL PROGRESS</span>
          </div>
        </section>

        {authOpen && !accessToken && (
          <AuthPanel
            initialEmail={email}
            onClose={() => setAuthOpen(false)}
            onAuthenticated={(token, authenticatedEmail) => {
              setAccessToken(token);
              setEmail(authenticatedEmail);
              setAuthOpen(false);
              setNotice("");
            }}
          />
        )}

        <MenuSection
          groups={menuGroups}
          loading={menuLoading}
          error={menuError}
          onRetry={loadMenu}
          onAdd={addToCart}
        />

        <CartCheckout
          cart={cart}
          kitchenName={activeKitchen}
          cartSubtotal={cartSubtotal}
          cartSummary={cartSummary}
          cartMessage={cartMessage}
          address={address}
          onAddressChange={(value) => {
            setAddress(value);
            setCheckoutPreview(null);
          }}
          scheduledFor={scheduledFor}
          onScheduledForChange={(value) => {
            setScheduledFor(value);
            setCheckoutPreview(null);
          }}
          repeatDays={repeatDays}
          onRepeatDaysChange={setDays}
          paymentMethod={paymentMethod}
          onPaymentMethodChange={(value) => {
            setPaymentMethod(value);
            setCheckoutPreview(null);
          }}
          onClear={clearCart}
          onRemove={removeFromCart}
          onQuantityChange={changeQuantity}
          onReview={reviewNewOrder}
          onConfirm={confirmNewOrder}
          onCancelReview={() => setCheckoutPreview(null)}
          preview={checkoutPreview}
          previewBusy={previewBusy}
          confirming={confirming}
          signedIn={Boolean(accessToken)}
          notice={notice}
        />

        {accessToken && (
          <OrderHistory
            orders={orders}
            scheduledFor={scheduledFor}
            onScheduledForChange={(value) => {
              setScheduledFor(value);
              setRepeatPreview(null);
            }}
            repeatDays={repeatDays}
            onRepeatDaysChange={setDays}
            paymentMethod={paymentMethod}
            onPaymentMethodChange={(value) => {
              setPaymentMethod(value);
              setRepeatPreview(null);
            }}
            onRefresh={() => loadOrders().catch((error) => setNotice(error.message))}
            onRepeat={reviewRepeatOrder}
            repeatPreview={repeatPreview}
            onConfirmRepeat={confirmRepeatOrder}
            onCancelRepeat={() => setRepeatPreview(null)}
            confirmingRepeat={confirmingRepeat}
            previewingOrderId={previewingOrderId}
            onCancelOrder={cancelOrder}
            cancellingOrderId={cancellingOrderId}
            notice={cart.length === 0 ? notice : ""}
          />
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
