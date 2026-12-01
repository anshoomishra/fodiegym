import { formatMoney } from "../../utils/format.js";
import BillingBreakdown from "./BillingBreakdown.jsx";

export default function OrderHistory({
  orders,
  scheduledFor,
  onScheduledForChange,
  repeatDays,
  onRepeatDaysChange,
  paymentMethod,
  onPaymentMethodChange,
  onRefresh,
  onRepeat,
  repeatPreview,
  onConfirmRepeat,
  onCancelRepeat,
  confirmingRepeat,
  previewingOrderId,
  onCancelOrder,
  cancellingOrderId,
  onPayOrder,
  payingOrderId,
  onShop,
  notice,
}) {
  const reviewingRepeat = Boolean(repeatPreview);
  const paymentGroups = new Map();
  for (const order of [...orders].sort((a, b) =>
    a.scheduled_for.localeCompare(b.scheduled_for),
  )) {
    if (
      order.payment_method !== "prepaid" ||
      order.status !== "pending_payment"
    ) {
      continue;
    }
    const key = order.repeat_group ?? order.public_id;
    const group = paymentGroups.get(key) ?? [];
    group.push(order);
    paymentGroups.set(key, group);
  }
  const firstPaymentOrderIds = new Set(
    [...paymentGroups.values()].map((group) => group[0].public_id),
  );

  return (
    <section id="orders" className="orders-section">
      <div className="section-heading">
        <div>
          <p className="eyebrow">ORDER HISTORY</p>
          <h2>Your orders</h2>
        </div>
        <button className="text-button" onClick={onRefresh}>Refresh</button>
      </div>
      <div className="repeat-planner">
        <label className="field">
          Next delivery
          <input
            type="datetime-local"
            value={scheduledFor}
            disabled={reviewingRepeat}
            onChange={(event) => onScheduledForChange(event.target.value)}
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
            disabled={reviewingRepeat}
            onChange={(event) => onRepeatDaysChange(event.target.value)}
          />
        </label>
        <label className="field">
          Payment for repeat
          <select
            value={paymentMethod}
            disabled={reviewingRepeat}
            onChange={(event) => onPaymentMethodChange(event.target.value)}
          >
            <option value="cod">Cash on delivery</option>
            <option value="prepaid">Prepaid with Razorpay</option>
          </select>
        </label>
      </div>
      {notice && <p className="notice order-notice">{notice}</p>}
      {repeatPreview && (
        <BillingBreakdown
          bill={repeatPreview.bill}
          title={`REPEAT · ${repeatPreview.order.kitchen_name}`}
          onConfirm={() => onConfirmRepeat(repeatPreview.order)}
          onCancel={onCancelRepeat}
          confirming={confirmingRepeat}
          confirmLabel="Confirm repeat order"
        />
      )}
      {orders.length === 0 ? (
        <div className="empty-state compact">
          <div className="empty-state-icon">↗</div>
          <h3>Your next favourite is one good meal away.</h3>
          <p>Placed orders, delivery plans, and billing details will appear here.</p>
          <button className="button primary" onClick={onShop}>
            Browse meals
          </button>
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
                  <details className="order-billing">
                    <summary>Billing details</summary>
                    <div className="billing-row">
                      <span>Subtotal</span>
                      <strong>{formatMoney(order.subtotal, order.currency)}</strong>
                    </div>
                    <div className="billing-row">
                      <span>GST ({order.tax_rate_percent}%)</span>
                      <strong>{formatMoney(order.tax_amount, order.currency)}</strong>
                    </div>
                  </details>
                </div>
                <div className="order-price">
                  <strong>{formatMoney(order.total_price, order.currency)}</strong>
                  <span className={`status-pill status-${order.status}`}>
                    {order.status.replaceAll("_", " ")}
                  </span>
                  <span className="muted small">
                    {order.payment_method === "cod"
                      ? "COD · due on delivery"
                      : {
                          pending: "Prepaid · payment pending",
                          paid: "Paid via Razorpay",
                          cancelled: "Payment cancelled",
                          refund_pending: "Refund in progress",
                          refunded: "Refunded",
                          refund_required: "Refund needs support",
                          failed: "Payment failed",
                          due: "Payment due",
                        }[order.payment_status] ?? "Prepaid"}
                  </span>
                </div>
              </div>
              <div className="order-actions">
                {firstPaymentOrderIds.has(order.public_id) && (
                  <button
                    className="button primary"
                    disabled={payingOrderId === order.public_id}
                    onClick={() => onPayOrder(order)}
                  >
                    {payingOrderId === order.public_id
                      ? "Opening secure checkout…"
                      : `Pay schedule (${paymentGroups.get(order.repeat_group ?? order.public_id).length} deliveries)`}
                  </button>
                )}
                <button
                  className="button secondary"
                  disabled={
                    order.status === "pending_payment" ||
                    order.status === "cancelled" ||
                    previewingOrderId === order.public_id
                  }
                  onClick={() => onRepeat(order)}
                >
                  {previewingOrderId === order.public_id
                    ? "Loading bill…"
                    : "Review repeat order"}
                </button>
                {order.can_cancel && (
                  <button
                    className="button danger"
                    disabled={cancellingOrderId === order.public_id}
                    onClick={() => onCancelOrder(order)}
                  >
                    {cancellingOrderId === order.public_id
                      ? "Cancelling…"
                      : order.payment_method === "prepaid"
                        ? "Cancel + request refund"
                        : "Cancel within 5 minutes"}
                  </button>
                )}
              </div>
              {order.can_cancel && order.cancellation_deadline && (
                <p className="muted small">
                  Cancel before {new Date(order.cancellation_deadline).toLocaleTimeString()}.
                  {order.payment_method === "cod"
                    ? " COD orders are confirmed automatically when this window closes."
                    : " Paid orders are refunded through Razorpay after cancellation."}
                </p>
              )}
            </article>
          ))}
        </div>
      )}
    </section>
  );
}
