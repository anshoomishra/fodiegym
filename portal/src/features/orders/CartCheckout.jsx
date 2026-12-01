import { formatMoney } from "../../utils/format.js";
import BillingBreakdown from "./BillingBreakdown.jsx";

export default function CartCheckout({
  cart,
  kitchenName,
  cartSubtotal,
  cartSummary,
  cartMessage,
  address,
  onAddressChange,
  scheduledFor,
  onScheduledForChange,
  repeatDays,
  onRepeatDaysChange,
  paymentMethod,
  onPaymentMethodChange,
  onClear,
  onRemove,
  onQuantityChange,
  onReview,
  onConfirm,
  onCancelReview,
  onShop,
  preview,
  previewBusy,
  confirming,
  signedIn,
  notice,
}) {
  const reviewing = Boolean(preview);

  return (
    <section className="order-section">
      <div className="section-heading">
        <div>
          <p className="eyebrow">YOUR ORDER</p>
          <h2>Plan your meals</h2>
        </div>
        {cart.length > 0 && (
          <button className="text-button" onClick={onClear} disabled={reviewing}>
            Clear cart
          </button>
        )}
      </div>
      {cartMessage && <p className="error-text">{cartMessage}</p>}
      {cart.length === 0 ? (
        <div className="empty-state compact">
          <div className="empty-state-icon">+</div>
          <h3>Your bag is taking a breather.</h3>
          <p>Find a meal you love and we’ll help you plan the rest.</p>
          <button className="button primary" onClick={onShop}>
            Explore the menu
          </button>
        </div>
      ) : (
        <div className="checkout-grid">
          <div className="cart-list">
            <p className="cart-kitchen">Ordering from {kitchenName}</p>
            {cart.map((line) => (
              <div className="cart-line" key={line.key}>
                <div>
                  <strong>{line.menuItem.name}</strong>
                  {line.available ? (
                    <span>
                      {formatMoney(line.quote.total_price, line.quote.currency)}
                      {" · "}{line.quote.weight_g} g{" "}
                      {line.quote.weight_is_estimated ? "estimated recipe weight" : "bowl weight"} each
                    </span>
                  ) : (
                    <span className="error-text">
                      This selection is no longer available. Remove it to continue.
                    </span>
                  )}
                  <label className="cart-quantity">
                    Quantity
                    <input
                      type="number"
                      min="1"
                      max="99"
                      value={line.quantity}
                      disabled={!line.available || reviewing}
                      onChange={(event) =>
                        onQuantityChange(line, Number(event.target.value) || 1)
                      }
                    />
                  </label>
                </div>
                <button
                  className="remove-button"
                  onClick={() => onRemove(line)}
                  disabled={reviewing}
                  aria-label={`Remove ${line.menuItem.name}`}
                >
                  Remove
                </button>
              </div>
            ))}
            {cart.every((line) => line.available) ? (
              <div className="billing-row">
                <span>Subtotal</span>
                <strong>{formatMoney(cartSubtotal, cart[0]?.menuItem.currency)}</strong>
              </div>
            ) : (
              <p className="error-text">
                Remove unavailable items to see the current subtotal and continue.
              </p>
            )}
            {cartSummary?.all_available && (
              <>
                <div className="billing-row">
                  <span>GST ({cartSummary.tax_rate_percent}%)</span>
                  <strong>{formatMoney(cartSummary.tax_amount, cartSummary.currency)}</strong>
                </div>
                <div className="cart-total">
                  <span>Estimated total per delivery</span>
                  <strong>{formatMoney(cartSummary.total_price, cartSummary.currency)}</strong>
                </div>
              </>
            )}
            <p className="muted small">
              Final prices and tax are recalculated by the server before confirmation.
              Delivery charges are not included.
            </p>
          </div>
          <form className="checkout-form" onSubmit={onReview}>
            <label className="field">
              Delivery address
              <textarea
                rows="3"
                maxLength="1000"
                value={address}
                disabled={reviewing}
                onChange={(event) => onAddressChange(event.target.value)}
                required
              />
            </label>
            <label className="field">
              First delivery
              <input
                type="datetime-local"
                value={scheduledFor}
                disabled={reviewing}
                onChange={(event) => onScheduledForChange(event.target.value)}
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
                  disabled={reviewing}
                  onChange={(event) => onRepeatDaysChange(event.target.value)}
                />
              </label>
              <label className="field">
                Payment
                <select
                  value={paymentMethod}
                  disabled={reviewing}
                  onChange={(event) => onPaymentMethodChange(event.target.value)}
                >
                  <option value="cod">Cash on delivery</option>
                  <option value="prepaid">Prepaid with Razorpay</option>
                </select>
              </label>
            </div>
            <p className="muted small">
              {repeatDays === 1
                ? "One order will be scheduled."
                : `One order per consecutive day for ${repeatDays} days.`}
              {paymentMethod === "prepaid" &&
                " Pay once by Razorpay for the full schedule; deliveries are confirmed after payment."}
            </p>
            <button
              type="submit"
              className="button primary full-button"
              disabled={
                reviewing ||
                previewBusy ||
                cart.some((line) => !line.available)
              }
            >
              {previewBusy ? "Calculating bill…" : "Review full bill"}
            </button>
            {!signedIn && (
              <p className="muted small">
                Sign in to save your cart and review the current server-calculated bill.
              </p>
            )}
            {notice && <p className="notice">{notice}</p>}
          </form>
        </div>
      )}
      {preview && (
        <BillingBreakdown
          bill={preview}
          title="CHECKOUT"
          onConfirm={onConfirm}
          onCancel={onCancelReview}
          confirming={confirming}
          confirmLabel="Confirm and place order"
        />
      )}
    </section>
  );
}
