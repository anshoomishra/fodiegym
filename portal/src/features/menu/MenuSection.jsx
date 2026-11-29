import { useMemo, useState } from "react";

import MealCard from "./MealCard.jsx";

const goalOptions = [
  ["weight_gain", "Weight gain"],
  ["weight_loss", "Weight loss"],
  ["weight_maintenance", "Weight maintenance"],
  ["muscle_building", "Muscle building"],
  ["general_fitness", "General fitness"],
];

export default function MenuSection({
  groups,
  loading,
  error,
  onRetry,
  onAdd,
}) {
  const [goal, setGoal] = useState("");
  const [query, setQuery] = useState("");
  const normalizedQuery = query.trim().toLowerCase();
  const visibleGroups = useMemo(
    () =>
      groups
        .map((group) => ({
          ...group,
          items: goal
            ? group.items.filter((item) => item.goal_category === goal)
            : group.items,
        }))
        .map((group) => ({
          ...group,
          items: normalizedQuery
            ? group.items.filter((item) => {
                const searchableText = [
                  item.name,
                  item.description,
                  item.category,
                  item.goal_category,
                  ...item.ingredients.map((ingredient) => ingredient.name),
                ]
                  .join(" ")
                  .toLowerCase();
                return searchableText.includes(normalizedQuery);
              })
            : group.items,
        }))
        .filter((group) => group.items.length > 0),
    [groups, goal, normalizedQuery],
  );

  return (
    <section id="menu" className="menu-section">
      <div className="section-heading">
        <div>
          <p className="eyebrow">GOOD FOOD, BUILT AROUND YOU</p>
          <h2>Find your feel-good meal</h2>
        </div>
        <span className="section-note">
          Price and nutrition are calculated from kitchen data.
        </span>
      </div>
      <div className="menu-controls">
        <label className="field search-field">
          Search dishes or ingredients
          <input
            type="search"
            placeholder="Try oats, paneer, weight loss…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </label>
        <label className="field goal-filter">
          Fitness goal
          <select value={goal} onChange={(event) => setGoal(event.target.value)}>
            <option value="">All goals</option>
            {goalOptions.map(([value, label]) => (
              <option value={value} key={value}>{label}</option>
            ))}
          </select>
        </label>
      </div>
      {loading && <p className="muted">Loading kitchens and menus…</p>}
      {error && (
        <div className="notice error-notice">
          {error}
          <button className="text-button" onClick={onRetry}>Try again</button>
        </div>
      )}
      {!loading && !error && groups.length === 0 && (
        <div className="empty-state">
          <h3>No published menu yet</h3>
          <p>Active kitchen menus will appear here when their dishes are approved.</p>
        </div>
      )}
      {!loading && !error && groups.length > 0 && visibleGroups.length === 0 && (
        <div className="empty-state">
          <p>No meals match those filters yet. Try another dish or fitness goal.</p>
        </div>
      )}
      {visibleGroups.map(({ kitchen, items }) => (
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
              <MealCard
                key={item.id}
                kitchen={kitchen}
                item={item}
                onAdd={onAdd}
              />
            ))}
          </div>
        </div>
      ))}
    </section>
  );
}
