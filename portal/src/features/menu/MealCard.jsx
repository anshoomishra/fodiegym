import { useState } from "react";

import { apiRequest } from "../../api/client.js";
import { formatMoney } from "../../utils/format.js";

const goalLabels = {
  weight_gain: "Weight gain",
  weight_loss: "Weight loss",
  weight_maintenance: "Weight maintenance",
  muscle_building: "Muscle building",
  general_fitness: "General fitness",
};

function servingWeight(item, portion) {
  if (portion?.bowl_weight_g) return Number(portion.bowl_weight_g);
  const multiplier = portion ? Number(portion.multiplier) : 1;
  return Number(item.weight_g) * multiplier;
}

export default function MealCard({ kitchen, item, onAdd }) {
  const [portionId, setPortionId] = useState("");
  const [quantity, setQuantity] = useState(1);
  const [quote, setQuote] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const selectedPortion = item.portions.find(
    (portion) => String(portion.id) === portionId,
  );
  const displayedWeight = servingWeight(item, selectedPortion);
  const weightLabel = item.weight_is_estimated
    ? "estimated recipe weight"
    : "bowl weight";

  async function addItem() {
    setBusy(true);
    setMessage("");
    try {
      const payload = portionId ? { portion_id: Number(portionId) } : {};
      const currentQuote = await apiRequest(
        `/nutrition/menu-items/${item.id}/quote/`,
        { method: "POST", body: payload },
      );
      setQuote(currentQuote);
      onAdd({
        key: `${item.id}:${portionId || "base"}`,
        kitchenId: kitchen.id,
        kitchenName: kitchen.name,
        menuItem: item,
        portionId: portionId ? Number(portionId) : null,
        quantity,
        quote: currentQuote,
      });
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="menu-card">
      <div
        className={`meal-art meal-art-${item.goal_category}`}
        aria-hidden="true"
      >
        <span>FODIEGYM KITCHEN</span>
        <strong>Fresh fuel<br />for your day.</strong>
        <i />
      </div>
      <div className="menu-card-heading">
        <div>
          <p className="card-kicker">
            {item.category.replaceAll("_", " ")} ·{" "}
            {item.veg_type.replaceAll("_", " ")}
          </p>
          <h3>{item.name}</h3>
        </div>
        <strong className="price">{formatMoney(item.base_price, item.currency)}</strong>
      </div>
      {item.description && <p className="muted">{item.description}</p>}
      <p className="goal-badge">{goalLabels[item.goal_category] ?? "General fitness"}</p>
      <p className="dish-meta">
        <span>
          {displayedWeight.toFixed(0)} g {weightLabel}
        </span>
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
        <ul className="ingredient-list">
          {item.ingredients.map((ingredient) => (
            <li key={ingredient.name}>
              <span>{ingredient.name}</span>
              <span>{ingredient.amount_g} g</span>
            </li>
          ))}
        </ul>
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
            <option value="">
              Base serving · {Number(item.weight_g).toFixed(0)} g
            </option>
            {item.portions.map((portion) => (
              <option value={portion.id} key={portion.id}>
                {portion.name} · {servingWeight(item, portion).toFixed(0)} g ·{" "}
                {formatMoney(
                  Number(item.base_price) + Number(portion.price_delta),
                  item.currency,
                )}
              </option>
            ))}
          </select>
        </label>
      )}
      <p className="muted fixed-recipe-note">Fixed recipe · ingredients cannot be changed</p>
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
          Server quote: {formatMoney(quote.total_price, quote.currency)} ·{" "}
          {quote.weight_g} g {quote.weight_is_estimated ? "estimated recipe weight" : "bowl weight"}
        </p>
      )}
      {message && <p className="error-text">{message}</p>}
    </article>
  );
}
