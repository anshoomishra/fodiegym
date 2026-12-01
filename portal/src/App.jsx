import { useEffect, useMemo, useRef, useState } from "react";

import { apiRequest, listFromPage } from "./api/client.js";
import { loadRazorpayCheckout } from "./api/razorpay.js";
import AuthPanel from "./features/auth/AuthPanel.jsx";
import MenuSection from "./features/menu/MenuSection.jsx";
import CartCheckout from "./features/orders/CartCheckout.jsx";
import FitnessHub from "./features/fitness/FitnessHub.jsx";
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
  const [pathname, setPathname] = useState(() => window.location.pathname);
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
  const [payingOrderId, setPayingOrderId] = useState("");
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
  const page =
    {
      "/": "menu",
      "/menu": "menu",
      "/cart": "cart",
      "/orders": "orders",
      "/fitness": "fitness",
    }[pathname] ?? "not-found";
  const cartCount = cart.reduce((total, line) => total + line.quantity, 0);

  function navigate(path) {
    if (window.location.pathname !== path) {
      window.history.pushState({}, "", path);
    }
    setPathname(path);
    setAuthOpen(false);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function navigateFromLink(event, path) {
    event.preventDefault();
    navigate(path);
  }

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

  async function startOrderPayment(order) {
    setPayingOrderId(order.public_id);
    setNotice("");
    try {
      const paymentOrder = await apiRequest(
        `/payments/orders/${order.public_id}/create/`,
        { method: "POST", authenticated: true, body: {} },
      );
      await loadRazorpayCheckout();
      const checkout = new window.Razorpay({
        key: paymentOrder.key_id,
        amount: paymentOrder.amount,
        currency: paymentOrder.currency,
        name: "FodieGym",
        description: paymentOrder.description,
        order_id: paymentOrder.order_id,
        handler: async (result) => {
          try {
            const verification = await apiRequest(
              `/payments/orders/${order.public_id}/verify/`,
              {
                method: "POST",
                authenticated: true,
                body: {
                  razorpay_order_id: result.razorpay_order_id,
                  razorpay_payment_id: result.razorpay_payment_id,
                  razorpay_signature: result.razorpay_signature,
                },
              },
            );
            await loadOrders();
            if (verification.payment_status === "paid") {
              setNotice("Payment verified. Your scheduled orders are confirmed.");
            } else if (verification.payment_status === "refund_pending") {
              setNotice(
                "Payment was captured after the schedule was cancelled. A full refund has been requested.",
              );
            } else if (verification.payment_status === "refund_required") {
              setNotice(
                "Payment was captured but needs refund support. Please contact the platform.",
              );
            } else if (verification.payment_status === "failed") {
              setNotice("Razorpay reported that payment failed. You can try again.");
            } else {
              setNotice(
                "Payment submitted. The schedule will update when Razorpay confirms capture.",
              );
            }
          } catch (error) {
            setNotice(
              `Payment was submitted but could not be verified: ${error.message}. Order status will update after Razorpay confirms it.`,
            );
          }
        },
      });
      checkout.on("payment.failed", (failure) => {
        setNotice(
          failure?.error?.description ?? "Payment failed. You can retry from order history.",
        );
      });
      checkout.open();
    } catch (error) {
      setNotice(error.message);
    } finally {
      setPayingOrderId("");
    }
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
    function syncPathname() {
      setPathname(window.location.pathname);
    }
    window.addEventListener("popstate", syncPathname);
    return () => window.removeEventListener("popstate", syncPathname);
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
      setCheckoutPreview(null);
      navigate("/orders");
      if (paymentMethod === "prepaid") {
        setNotice(
          `${createdOrders.length} scheduled order(s) total ${formatMoney(checkoutPreview.schedule_total, checkoutPreview.currency)}. Complete one payment to confirm the full schedule.`,
        );
        await startOrderPayment(createdOrders[0]);
      } else {
        setNotice(
          `${createdOrders.length} COD order(s) placed for ${formatMoney(checkoutPreview.schedule_total, checkoutPreview.currency)}. Cancel within 5 minutes or the orders will be confirmed.`,
        );
      }
      try {
        await apiRequest("/orders/cart/", {
          method: "DELETE",
          authenticated: true,
        });
        applyCartResponse(await apiRequest("/orders/cart/", { authenticated: true }));
      } catch (error) {
        setNotice(`Order created, but the cart could not be cleared: ${error.message}`);
      }
      try {
        await loadOrders();
      } catch (error) {
        setNotice(`Order created, but order history could not be refreshed: ${error.message}`);
      }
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
          ? `${created.length} repeat order(s) created. One payment will cover the full schedule.`
          : `${created.length} repeat COD order(s) placed. Cancel within 5 minutes or they will be confirmed.`;
      setRepeatPreview(null);
      setNotice(successMessage);
      if (paymentMethod === "prepaid") {
        await startOrderPayment(created[0]);
      }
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
      const cancelled = await apiRequest(`/orders/${order.public_id}/cancel/`, {
        method: "POST",
        authenticated: true,
      });
      await loadOrders();
      setNotice(
        cancelled.payment_status === "refund_pending"
          ? "Order cancelled. Your Razorpay refund has been requested."
          : "Order cancelled.",
      );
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
        <div className="nav-inner">
          <a
            className="brand"
            href="/menu"
            onClick={(event) => navigateFromLink(event, "/menu")}
          >
            <span className="brand-mark">F</span>
            <span>Fodie<span>Gym</span></span>
          </a>
          <nav className="primary-nav" aria-label="Main navigation">
            <a
              className={page === "menu" ? "nav-link active" : "nav-link"}
              href="/menu"
              onClick={(event) => navigateFromLink(event, "/menu")}
            >
              Meals
            </a>
            <a
              className={page === "fitness" ? "nav-link active" : "nav-link"}
              href="/fitness"
              onClick={(event) => navigateFromLink(event, "/fitness")}
            >
              Fitness
            </a>
            <a
              className={page === "cart" ? "nav-link active cart-nav-link" : "nav-link cart-nav-link"}
              href="/cart"
              onClick={(event) => navigateFromLink(event, "/cart")}
            >
              Your bag <span className="cart-count">{cartCount}</span>
            </a>
            {accessToken && (
              <a
                className={page === "orders" ? "nav-link active" : "nav-link"}
                href="/orders"
                onClick={(event) => navigateFromLink(event, "/orders")}
              >
                My orders
              </a>
            )}
          </nav>
          <div className="account-actions">
            {accessToken ? (
              <>
                <span className="account-email">{email}</span>
                <button className="button account-button" onClick={logout}>
                  Sign out
                </button>
              </>
            ) : (
              <button
                className="button account-button"
                onClick={() => {
                  setAuthOpen(true);
                  setNotice("");
                }}
              >
                Sign in
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="page-content">
        {page === "menu" && (
          <>
            <section className="hero">
              <div className="hero-copy">
                <p className="eyebrow">KANPUR · FRESHLY PREPARED</p>
                <h1>Make good food <em>part of your routine.</em></h1>
                <p className="description">
                  Thoughtful meals, transparent nutrition, and easy scheduling.
                  Find a dish that fits your day—and your goals.
                </p>
                <div className="hero-actions">
                  <a className="button primary hero-button" href="#menu">
                    Explore the menu <span aria-hidden="true">↓</span>
                  </a>
                  <span className="hero-assurance">Real ingredients. Clear prices.</span>
                </div>
                <div className="hero-proof">
                  <span><strong>01</strong> Verified nutrition</span>
                  <span><strong>02</strong> Made for your goals</span>
                  <span><strong>03</strong> Easy meal planning</span>
                </div>
              </div>
              <div className="hero-visual" aria-hidden="true">
                <div className="hero-sun" />
                <div className="hero-plate">
                  <span className="plate-leaf leaf-one" />
                  <span className="plate-leaf leaf-two" />
                  <span className="plate-leaf leaf-three" />
                  <span className="plate-seed seed-one" />
                  <span className="plate-seed seed-two" />
                  <span className="plate-seed seed-three" />
                </div>
                <div className="hero-sticker">
                  <span>GOOD FOOD</span>
                  <strong>GOOD<br />ENERGY</strong>
                </div>
              </div>
            </section>

            <div className="trust-strip" aria-label="FodieGym benefits">
              <span>Nutrition you can understand</span>
              <i />
              <span>Prices before you confirm</span>
              <i />
              <span>Meals planned your way</span>
            </div>

            <MenuSection
              groups={menuGroups}
              loading={menuLoading}
              error={menuError}
              onRetry={loadMenu}
              onAdd={addToCart}
            />
          </>
        )}

        {page === "cart" && (
          <>
            <section className="page-intro">
              <div>
                <p className="eyebrow">YOUR NEXT GOOD CHOICE</p>
                <h1>Your picks,<br /><em>your plan.</em></h1>
                <p>
                  Set your delivery details and review every rupee before you
                  place an order. Choose one meal or plan a run of daily meals.
                </p>
              </div>
              <div className="intro-note">
                <span className="intro-note-icon">01</span>
                <strong>Clear, upfront billing</strong>
                <span>Meal subtotal + GST. No surprises at checkout.</span>
              </div>
            </section>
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
              onShop={() => navigate("/menu")}
              preview={checkoutPreview}
              previewBusy={previewBusy}
              confirming={confirming}
              signedIn={Boolean(accessToken)}
              notice={notice}
            />
          </>
        )}

        {page === "orders" && (
          <>
            <section className="page-intro orders-intro">
              <div>
                <p className="eyebrow">YOUR FOOD JOURNEY</p>
                <h1>Good choices,<br /><em>all in one place.</em></h1>
                <p>
                  Check upcoming deliveries, see your full billing details, or
                  repeat a favourite meal with a fresh price review.
                </p>
              </div>
              <div className="intro-note">
                <span className="intro-note-icon">02</span>
                <strong>Stay in control</strong>
                <span>Track order status and cancel COD orders within five minutes.</span>
              </div>
            </section>
            {accessToken ? (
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
                onPayOrder={startOrderPayment}
                payingOrderId={payingOrderId}
                onShop={() => navigate("/menu")}
                notice={notice}
              />
            ) : (
              <section className="sign-in-prompt">
                <div className="prompt-mark">F</div>
                <p className="eyebrow">MEMBER SPACE</p>
                <h2>Your orders are waiting here.</h2>
                <p>Sign in to see deliveries, repeat meals, and manage your orders.</p>
                <button
                  className="button primary"
                  onClick={() => setAuthOpen(true)}
                >
                  Sign in to continue
                </button>
              </section>
            )}
          </>
        )}

        {page === "fitness" && (
          <FitnessHub
            signedIn={Boolean(accessToken)}
            onSignIn={() => setAuthOpen(true)}
          />
        )}

        {page === "not-found" && (
          <section className="sign-in-prompt">
            <p className="eyebrow">PAGE NOT FOUND</p>
            <h1>Let’s find you something good.</h1>
            <button className="button primary" onClick={() => navigate("/menu")}>
              Browse meals
            </button>
          </section>
        )}
      </main>

      {authOpen && !accessToken && (
        <div
          className="auth-overlay"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setAuthOpen(false);
          }}
        >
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
        </div>
      )}

      <footer className="site-footer">
        <a className="footer-brand" href="/menu" onClick={(event) => navigateFromLink(event, "/menu")}>
          FodieGym
        </a>
        <span>Good food for stronger, brighter days · Kanpur</span>
        <a href="http://localhost:8000/healthz/" target="_blank" rel="noreferrer">
          Service status
        </a>
      </footer>
    </div>
  );
}
