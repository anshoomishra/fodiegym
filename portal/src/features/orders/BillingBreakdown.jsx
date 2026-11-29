import { formatMoney } from "../../utils/format.js";

export default function BillingBreakdown({
  bill,
  title = "Bill review",
  onConfirm,
  onCancel,
  confirming = false,
  confirmLabel = "Confirm order",
}) {
  if (!bill) return null;

  return (
    <section className="billing-review" aria-label={title}>
      <div>
        <p className="eyebrow">{title}</p>
        <h3>Review before confirming</h3>
      </div>
      <div className="billing-lines">
        {bill.items.map((item, index) => (
          <div className="billing-row" key={`${item.menu_item_id}-${index}`}>
            <span>
              {item.quantity} × {item.menu_item_name}
              {item.portion_name ? ` · ${item.portion_name}` : ""}
            </span>
            <strong>{formatMoney(item.line_subtotal, bill.currency)}</strong>
          </div>
        ))}
        <div className="billing-row">
          <span>Subtotal per delivery</span>
          <strong>{formatMoney(bill.subtotal, bill.currency)}</strong>
        </div>
        <div className="billing-row">
          <span>GST ({bill.tax_rate_percent}%) per delivery</span>
          <strong>{formatMoney(bill.tax_amount, bill.currency)}</strong>
        </div>
        <div className="billing-row billing-total">
          <span>Total per delivery</span>
          <strong>{formatMoney(bill.total_price, bill.currency)}</strong>
        </div>
        {bill.repeat_days > 1 && (
          <>
            <div className="billing-row">
              <span>
                Schedule subtotal ({bill.repeat_days} deliveries)
              </span>
              <strong>{formatMoney(bill.schedule_subtotal, bill.currency)}</strong>
            </div>
            <div className="billing-row">
              <span>Schedule GST</span>
              <strong>{formatMoney(bill.schedule_tax_amount, bill.currency)}</strong>
            </div>
            <div className="billing-row billing-total">
              <span>Schedule total</span>
              <strong>{formatMoney(bill.schedule_total, bill.currency)}</strong>
            </div>
          </>
        )}
      </div>
      <p className="muted small">
        GST is added to menu prices. Delivery charges are not included.
      </p>
      <div className="billing-actions">
        <button
          type="button"
          className="button primary"
          onClick={onConfirm}
          disabled={confirming}
        >
          {confirming ? "Confirming…" : confirmLabel}
        </button>
        <button
          type="button"
          className="button secondary"
          onClick={onCancel}
          disabled={confirming}
        >
          Back
        </button>
      </div>
    </section>
  );
}
