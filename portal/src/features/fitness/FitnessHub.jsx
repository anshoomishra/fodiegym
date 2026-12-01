import { useEffect, useState } from "react";

import { apiRequest, listFromPage } from "../../api/client.js";
import { formatMoney } from "../../utils/format.js";

const EMPTY_EXERCISE = {
  exercise_name: "",
  sets: "3",
  reps_per_set: "10",
  duration_minutes: "",
};
const EMPTY_MEAL = { meal_name: "", meal_type: "other", status: "taken" };
let razorpayScriptPromise;

function loadRazorpayCheckout() {
  if (window.Razorpay) return Promise.resolve();
  if (!razorpayScriptPromise) {
    razorpayScriptPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = "https://checkout.razorpay.com/v1/checkout.js";
      script.onload = () => {
        if (window.Razorpay) resolve();
        else reject(new Error("Razorpay Checkout did not initialize."));
      };
      script.onerror = () => reject(new Error("Could not load Razorpay Checkout."));
      document.body.appendChild(script);
    }).catch((loadError) => {
      razorpayScriptPromise = null;
      throw loadError;
    });
  }
  return razorpayScriptPromise;
}

function goalLabel(goal) {
  return (goal ?? "general_fitness")
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function programOpen(enrollments, programId) {
  return enrollments.some(
    (enrollment) =>
      enrollment.program.id === programId &&
      ["active", "pending_payment"].includes(enrollment.status),
  );
}

function buddyLabel(connection) {
  if (connection.status === "accepted") return "Connected";
  if (connection.incoming) return "Invitation received";
  return "Invitation sent";
}

export default function FitnessHub({ signedIn, onSignIn }) {
  const [programs, setPrograms] = useState([]);
  const [enrollments, setEnrollments] = useState([]);
  const [buddies, setBuddies] = useState([]);
  const [trainerEnrollments, setTrainerEnrollments] = useState([]);
  const [selectedEnrollmentId, setSelectedEnrollmentId] = useState("");
  const [checkIns, setCheckIns] = useState([]);
  const [measurements, setMeasurements] = useState([]);
  const [schedule, setSchedule] = useState(null);
  const [trainerLogs, setTrainerLogs] = useState({});
  const [buddySummaries, setBuddySummaries] = useState({});
  const [exerciseLogs, setExerciseLogs] = useState([{ ...EMPTY_EXERCISE }]);
  const [mealLogs, setMealLogs] = useState([{ ...EMPTY_MEAL }]);
  const [measurement, setMeasurement] = useState({
    weight_kg: "",
    waist_cm: "",
    hip_cm: "",
    chest_cm: "",
  });
  const [energyLevel, setEnergyLevel] = useState("3");
  const [checkInNotes, setCheckInNotes] = useState("");
  const [inviteEmail, setInviteEmail] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const activeEnrollments = enrollments.filter(
    (enrollment) => enrollment.status === "active",
  );
  const selectedEnrollment = activeEnrollments.find(
    (enrollment) => String(enrollment.id) === String(selectedEnrollmentId),
  );

  async function loadHub() {
    setLoading(true);
    setError("");
    try {
      const programData = await apiRequest("/fitness/programs/");
      setPrograms(listFromPage(programData));
      if (!signedIn) {
        setEnrollments([]);
        setBuddies([]);
        setTrainerEnrollments([]);
        return;
      }

      const [enrollmentData, buddyData, trainerData] = await Promise.all([
        apiRequest("/fitness/enrollments/", { authenticated: true }),
        apiRequest("/fitness/buddies/", { authenticated: true }),
        apiRequest("/fitness/trainer/enrollments/", { authenticated: true }),
      ]);
      const nextEnrollments = listFromPage(enrollmentData);
      setEnrollments(nextEnrollments);
      setBuddies(listFromPage(buddyData));
      setTrainerEnrollments(listFromPage(trainerData));
      setSelectedEnrollmentId((current) => {
        if (
          nextEnrollments.some(
            (enrollment) =>
              String(enrollment.id) === String(current) &&
              enrollment.status === "active",
          )
        ) {
          return current;
        }
        return String(
          nextEnrollments.find((enrollment) => enrollment.status === "active")
            ?.id ?? "",
        );
      });
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setLoading(false);
    }
  }

  async function loadEnrollmentDetails(enrollmentId) {
    if (!signedIn || !enrollmentId) {
      setCheckIns([]);
      setMeasurements([]);
      setSchedule(null);
      return;
    }
    try {
      const [checkInData, measurementData, nextDay] = await Promise.all([
        apiRequest(`/fitness/enrollments/${enrollmentId}/check-ins/`, {
          authenticated: true,
        }),
        apiRequest(`/fitness/enrollments/${enrollmentId}/measurements/`, {
          authenticated: true,
        }),
        apiRequest(`/fitness/enrollments/${enrollmentId}/schedule/`, {
          authenticated: true,
        }),
      ]);
      setCheckIns(listFromPage(checkInData));
      setMeasurements(listFromPage(measurementData));
      setSchedule(nextDay);
    } catch (requestError) {
      setError(requestError.message);
      setSchedule(null);
    }
  }

  useEffect(() => {
    loadHub();
  }, [signedIn]);

  useEffect(() => {
    loadEnrollmentDetails(selectedEnrollmentId);
  }, [selectedEnrollmentId, signedIn]);

  async function joinProgram(program) {
    if (!signedIn) {
      onSignIn();
      return;
    }
    setBusy(`join-${program.id}`);
    setError("");
    setNotice("");
    try {
      const enrollment = await apiRequest(`/fitness/programs/${program.id}/enroll/`, {
        method: "POST",
        authenticated: true,
        body: {},
      });
      await loadHub();
      if (enrollment.status === "pending_payment") {
        await startEnrollmentPayment(enrollment);
      } else {
        setNotice("You’re enrolled. Your coach-set plan is ready.");
      }
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy((current) =>
        current === `join-${program.id}` ? "" : current,
      );
    }
  }

  async function startEnrollmentPayment(enrollment) {
    const busyKey = `payment-${enrollment.id}`;
    setBusy(busyKey);
    setError("");
    setNotice("");
    let checkoutCallbackReceived = false;
    try {
      const order = await apiRequest(
        `/fitness/enrollments/${enrollment.id}/create-payment/`,
        {
          method: "POST",
          authenticated: true,
          body: {},
        },
      );
      await loadRazorpayCheckout();
      const checkout = new window.Razorpay({
        key: order.key_id,
        amount: order.amount,
        currency: order.currency,
        name: "GymTech AI",
        description: order.description,
        order_id: order.order_id,
        handler: async (result) => {
          checkoutCallbackReceived = true;
          try {
            const verification = await apiRequest(
              `/fitness/enrollments/${enrollment.id}/verify-payment/`,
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
            await loadHub();
            if (verification.payment_status === "paid") {
              setNotice("Payment verified. Your fitness plan is now active.");
            } else if (verification.payment_status === "refund_required") {
              setError(
                "Payment was captured but could not activate this plan. Please contact support for a refund.",
              );
            } else if (verification.payment_status === "failed") {
              setError("Razorpay reported that this payment failed. You can retry.");
            } else {
              setNotice(
                "Payment submitted. Your plan will activate after Razorpay confirms capture.",
              );
            }
          } catch (verificationError) {
            setError(
              `${verificationError.message} Your enrollment remains pending until payment is verified.`,
            );
          } finally {
            setBusy((current) => (current === busyKey ? "" : current));
          }
        },
        modal: {
          ondismiss: () => {
            if (!checkoutCallbackReceived) {
              setBusy((current) => (current === busyKey ? "" : current));
              setNotice("Payment was not completed. You can retry from your enrollment.");
            }
          },
        },
      });
      checkout.on("payment.failed", (result) => {
        checkoutCallbackReceived = true;
        const description =
          result?.error?.description || "Razorpay reported that this payment failed.";
        setError(description);
        setBusy((current) => (current === busyKey ? "" : current));
      });
      checkout.open();
      setNotice("Complete your payment in the Razorpay checkout window.");
    } catch (paymentError) {
      setError(paymentError.message);
      setBusy((current) => (current === busyKey ? "" : current));
    }
  }

  async function submitCheckIn(event) {
    event.preventDefault();
    if (!selectedEnrollment) return;
    setBusy("check-in");
    setError("");
    setNotice("");
    const body = {
      energy_level: Number(energyLevel),
      notes: checkInNotes,
      exercise_logs: exerciseLogs
        .filter((row) => row.exercise_name.trim())
        .map((row) => ({
          exercise_name: row.exercise_name.trim(),
          sets: Number(row.sets || 1),
          ...(row.reps_per_set
            ? { reps_per_set: Number(row.reps_per_set) }
            : {}),
          ...(row.duration_minutes
            ? { duration_minutes: Number(row.duration_minutes) }
            : {}),
        })),
      meal_logs: mealLogs
        .filter((row) => row.meal_name.trim())
        .map((row) => ({ ...row, meal_name: row.meal_name.trim() })),
    };
    try {
      await apiRequest(
        `/fitness/enrollments/${selectedEnrollment.id}/check-ins/`,
        { method: "POST", authenticated: true, body },
      );
      setNotice("Today’s activity and meal check-in was saved.");
      setCheckInNotes("");
      await loadEnrollmentDetails(selectedEnrollment.id);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function submitMeasurement(event) {
    event.preventDefault();
    if (!selectedEnrollment) return;
    const body = Object.fromEntries(
      Object.entries(measurement)
        .filter(([, value]) => value !== "")
        .map(([key, value]) => [key, Number(value)]),
    );
    setBusy("measurement");
    setError("");
    setNotice("");
    try {
      await apiRequest(
        `/fitness/enrollments/${selectedEnrollment.id}/measurements/`,
        { method: "POST", authenticated: true, body },
      );
      setNotice("Your private progress measurement was saved.");
      setMeasurement({
        weight_kg: "",
        waist_cm: "",
        hip_cm: "",
        chest_cm: "",
      });
      await loadEnrollmentDetails(selectedEnrollment.id);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function sendBuddyInvite(event) {
    event.preventDefault();
    setBusy("buddy-invite");
    setError("");
    setNotice("");
    try {
      await apiRequest("/fitness/buddies/", {
        method: "POST",
        authenticated: true,
        body: { recipient_email: inviteEmail },
      });
      setInviteEmail("");
      setNotice("Invitation sent. Progress stays private unless you share it.");
      await loadHub();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function updateBuddy(connection, action, body = {}) {
    setBusy(`buddy-${connection.id}`);
    setError("");
    setNotice("");
    try {
      if (action === "accept" || action === "decline") {
        await apiRequest(`/fitness/buddies/${connection.id}/${action}/`, {
          method: "POST",
          authenticated: true,
          body: {},
        });
      } else {
        await apiRequest(`/fitness/buddies/${connection.id}/sharing/`, {
          method: "PATCH",
          authenticated: true,
          body,
        });
      }
      await loadHub();
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function loadBuddySummary(connection) {
    setBusy(`summary-${connection.id}`);
    setError("");
    try {
      const summary = await apiRequest(
        `/fitness/buddies/${connection.id}/summary/`,
        { authenticated: true },
      );
      setBuddySummaries((current) => ({
        ...current,
        [connection.id]: summary,
      }));
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  async function trainerAction(enrollment, action) {
    setBusy(`trainer-${enrollment.id}`);
    setError("");
    setNotice("");
    try {
      if (action === "payment") {
        await apiRequest(
          `/fitness/trainer/enrollments/${enrollment.id}/confirm-payment/`,
          { method: "POST", authenticated: true, body: {} },
        );
        setNotice("Payment recorded and enrollment activated.");
        await loadHub();
      } else {
        const checkInData = await apiRequest(
          `/fitness/trainer/enrollments/${enrollment.id}/check-ins/`,
          { authenticated: true },
        );
        setTrainerLogs((current) => ({
          ...current,
          [enrollment.id]: listFromPage(checkInData),
        }));
      }
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy("");
    }
  }

  function updateExercise(index, field, value) {
    setExerciseLogs((rows) =>
      rows.map((row, rowIndex) =>
        rowIndex === index ? { ...row, [field]: value } : row,
      ),
    );
  }

  function updateMeal(index, field, value) {
    setMealLogs((rows) =>
      rows.map((row, rowIndex) =>
        rowIndex === index ? { ...row, [field]: value } : row,
      ),
    );
  }

  return (
    <div className="fitness-hub">
      <section className="fitness-hero">
        <div>
          <p className="eyebrow">GYM BUDDIES · PERSONAL PROGRESS</p>
          <h1>Small steps.<br /><em>Stronger together.</em></h1>
          <p>
            Join a trainer-led goal plan, record your workouts and meals, and
            get tomorrow’s schedule from your coach’s plan.
          </p>
        </div>
        <div className="fitness-hero-note">
          <span className="fitness-hero-icon">FG</span>
          <strong>Your health data stays yours.</strong>
          <span>Buddy summaries are opt-in. Measurements and meal logs stay private.</span>
        </div>
      </section>

      {(error || notice) && (
        <div
          className={error ? "fitness-message error" : "fitness-message success"}
          role={error ? "alert" : "status"}
        >
          <span>{error || notice}</span>
          <button
            className="fitness-message-close"
            onClick={() => {
              setError("");
              setNotice("");
            }}
            aria-label="Dismiss message"
          >
            ×
          </button>
        </div>
      )}

      <section className="fitness-section">
        <div className="fitness-section-heading">
          <div>
            <p className="eyebrow">FIND YOUR NEXT PROGRAM</p>
            <h2>Choose a goal, start at your pace.</h2>
          </div>
          <span className="fitness-section-meta">
            Trainer-led · fixed duration
          </span>
        </div>
        {loading ? (
          <p className="fitness-muted">Loading programs…</p>
        ) : programs.length === 0 ? (
          <div className="fitness-empty">
            <strong>No programs are published yet.</strong>
            <span>Ask a gym trainer or owner to publish the first program.</span>
          </div>
        ) : (
          <div className="fitness-program-grid">
            {programs.map((program) => {
              const alreadyEnrolled = programOpen(enrollments, program.id);
              const atCapacity =
                program.max_participants !== null &&
                program.enrolled_count >= program.max_participants;
              return (
                <article className="fitness-program-card" key={program.id}>
                  <div className="fitness-card-topline">
                    <span className="fitness-goal-pill">
                      {goalLabel(program.goal)}
                    </span>
                    <span className="fitness-duration">
                      {program.duration_days} days
                    </span>
                  </div>
                  <h3>{program.title}</h3>
                  <p className="fitness-program-gym">
                    {program.gym_name} · {program.city}
                  </p>
                  <p className="fitness-program-description">
                    {program.description || "A trainer-guided fitness plan."}
                  </p>
                  {program.weekly_schedule?.length > 0 && (
                    <p className="fitness-plan-count">
                      {program.weekly_schedule.length}-day coach-set schedule
                    </p>
                  )}
                  <div className="fitness-program-footer">
                    <strong>
                      {Number(program.subscription_price) === 0
                        ? "Free"
                        : formatMoney(program.subscription_price, program.currency)}
                    </strong>
                    <button
                      className="button primary"
                      disabled={alreadyEnrolled || atCapacity || busy === `join-${program.id}`}
                      onClick={() => joinProgram(program)}
                    >
                      {alreadyEnrolled
                        ? "Already enrolled"
                        : atCapacity
                          ? "Full"
                          : busy === `join-${program.id}`
                            ? "Joining…"
                            : "Join program"}
                    </button>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      {!signedIn && (
        <section className="fitness-signin">
          <p className="eyebrow">MEMBER SPACE</p>
          <h2>Sign in to track your plan.</h2>
          <p>
            Browse programs above, then sign in to enroll, check in, and invite
            a gym buddy.
          </p>
          <button className="button primary" onClick={onSignIn}>
            Sign in to continue
          </button>
        </section>
      )}

      {signedIn && (
        <>
          <section className="fitness-section">
            <div className="fitness-section-heading">
              <div>
                <p className="eyebrow">YOUR TRAINING SPACE</p>
                <h2>Today’s effort, tomorrow’s plan.</h2>
              </div>
              {activeEnrollments.length > 1 && (
                <label className="fitness-select-label">
                  Active program
                  <select
                    value={selectedEnrollmentId}
                    onChange={(event) => setSelectedEnrollmentId(event.target.value)}
                  >
                    {activeEnrollments.map((enrollment) => (
                      <option key={enrollment.id} value={enrollment.id}>
                        {enrollment.program.title}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </div>

            {enrollments.length === 0 ? (
              <div className="fitness-empty">
                <strong>Your plan will appear here after you enroll.</strong>
                <span>Free plans start right away. Paid plans activate after Razorpay confirms payment.</span>
              </div>
            ) : (
              <>
                <div className="fitness-enrollment-list">
                  {enrollments.map((enrollment) => (
                    <article
                      className={
                        enrollment.status === "active"
                          ? "fitness-enrollment-card active"
                          : "fitness-enrollment-card"
                      }
                      key={enrollment.id}
                    >
                      <div>
                        <strong>{enrollment.program.title}</strong>
                        <span>
                          {goalLabel(enrollment.program.goal)} ·{" "}
                          {enrollment.status === "active"
                            ? `${enrollment.start_date} to ${enrollment.end_date}`
                            : "Waiting for payment confirmation"}
                        </span>
                      </div>
                      <span className={`fitness-status ${enrollment.status}`}>
                        {enrollment.status.replaceAll("_", " ")}
                      </span>
                      {enrollment.status === "pending_payment" && (
                        <button
                          className="button secondary small"
                          disabled={busy === `payment-${enrollment.id}`}
                          onClick={() => startEnrollmentPayment(enrollment)}
                        >
                          {busy === `payment-${enrollment.id}`
                            ? "Opening checkout…"
                            : "Pay with Razorpay"}
                        </button>
                      )}
                    </article>
                  ))}
                </div>

                {selectedEnrollment ? (
                  <div className="fitness-dashboard-grid">
                    <section className="fitness-panel schedule-panel">
                      <div className="fitness-panel-heading">
                        <div>
                          <p className="eyebrow">NEXT DAY</p>
                          <h3>{schedule?.title || "Your next-day schedule"}</h3>
                        </div>
                        {schedule?.scheduled_for && (
                          <span className="fitness-date">
                            {schedule.scheduled_for}
                          </span>
                        )}
                      </div>
                      {schedule?.source === "trainer_plan" ? (
                        <>
                          {schedule.workout_notes && (
                            <p>{schedule.workout_notes}</p>
                          )}
                          {schedule.exercise_targets?.length > 0 && (
                            <ul className="fitness-target-list">
                              {schedule.exercise_targets.map((target, index) => (
                                <li key={`${target.name}-${index}`}>
                                  <strong>{target.name}</strong>
                                  <span>
                                    {target.target_sets} sets
                                    {target.target_reps
                                      ? ` · ${target.target_reps} reps`
                                      : ""}
                                    {target.target_duration_minutes
                                      ? ` · ${target.target_duration_minutes} min`
                                      : ""}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          )}
                          {schedule.meal_guidance && (
                            <div className="fitness-guidance">
                              <strong>Coach’s meal guidance</strong>
                              <p>{schedule.meal_guidance}</p>
                            </div>
                          )}
                          {schedule.recovery_notes && (
                            <p className="fitness-recovery">
                              {schedule.recovery_notes}
                            </p>
                          )}
                        </>
                      ) : (
                        <p className="fitness-muted">
                          {schedule?.source === "program_ends_today"
                            ? "Your program ends today. Check with your trainer about the next plan."
                            : "Your trainer hasn’t added a schedule for this day yet. No exercises or nutrition targets have been invented."}
                        </p>
                      )}
                      {schedule?.adherence?.note && (
                        <div className="fitness-adherence">
                          <span>Based on today’s log</span>
                          <p>{schedule.adherence.note}</p>
                        </div>
                      )}
                      <p className="fitness-disclaimer">
                        This schedule follows trainer-entered targets; it is not medical advice.
                      </p>
                    </section>

                    <section className="fitness-panel">
                      <div className="fitness-panel-heading">
                        <div>
                          <p className="eyebrow">DAILY CHECK-IN</p>
                          <h3>Log movement & meals</h3>
                        </div>
                      </div>
                      <form className="fitness-form" onSubmit={submitCheckIn}>
                        <div className="fitness-form-row">
                          <label>
                            Energy today
                            <select
                              value={energyLevel}
                              onChange={(event) => setEnergyLevel(event.target.value)}
                            >
                              <option value="1">1 — Low</option>
                              <option value="2">2</option>
                              <option value="3">3 — Steady</option>
                              <option value="4">4</option>
                              <option value="5">5 — High</option>
                            </select>
                          </label>
                          <label className="fitness-form-wide">
                            Notes <span className="fitness-optional">optional</span>
                            <input
                              value={checkInNotes}
                              onChange={(event) => setCheckInNotes(event.target.value)}
                              maxLength={1000}
                              placeholder="How did the session feel?"
                            />
                          </label>
                        </div>

                        <div className="fitness-log-group">
                          <div className="fitness-log-heading">
                            <strong>Exercises</strong>
                            <button
                              type="button"
                              className="fitness-text-button"
                              onClick={() =>
                                setExerciseLogs((rows) => [...rows, { ...EMPTY_EXERCISE }])
                              }
                            >
                              + Add exercise
                            </button>
                          </div>
                          {exerciseLogs.map((row, index) => (
                            <div className="fitness-log-row" key={`exercise-${index}`}>
                              <label className="fitness-exercise-name">
                                Exercise
                                <input
                                  value={row.exercise_name}
                                  onChange={(event) =>
                                    updateExercise(index, "exercise_name", event.target.value)
                                  }
                                  maxLength={100}
                                  placeholder="Push-ups, chin-ups…"
                                />
                              </label>
                              <label>
                                Sets
                                <input
                                  type="number"
                                  min="1"
                                  value={row.sets}
                                  onChange={(event) =>
                                    updateExercise(index, "sets", event.target.value)
                                  }
                                />
                              </label>
                              <label>
                                Reps / set
                                <input
                                  type="number"
                                  min="1"
                                  value={row.reps_per_set}
                                  onChange={(event) =>
                                    updateExercise(index, "reps_per_set", event.target.value)
                                  }
                                />
                              </label>
                              {exerciseLogs.length > 1 && (
                                <button
                                  type="button"
                                  className="fitness-remove-button"
                                  onClick={() =>
                                    setExerciseLogs((rows) =>
                                      rows.filter((_, rowIndex) => rowIndex !== index),
                                    )
                                  }
                                  aria-label="Remove exercise"
                                >
                                  ×
                                </button>
                              )}
                            </div>
                          ))}
                        </div>

                        <div className="fitness-log-group">
                          <div className="fitness-log-heading">
                            <strong>Meals & diet adherence</strong>
                            <button
                              type="button"
                              className="fitness-text-button"
                              onClick={() => setMealLogs((rows) => [...rows, { ...EMPTY_MEAL }])}
                            >
                              + Add meal
                            </button>
                          </div>
                          <p className="fitness-helper">
                            Meal names are your notes. Nutrition is only shown for verified menu items.
                          </p>
                          {mealLogs.map((row, index) => (
                            <div className="fitness-log-row meal-log-row" key={`meal-${index}`}>
                              <label className="fitness-exercise-name">
                                Meal or diet item
                                <input
                                  value={row.meal_name}
                                  onChange={(event) =>
                                    updateMeal(index, "meal_name", event.target.value)
                                  }
                                  maxLength={160}
                                  placeholder="Meal name"
                                />
                              </label>
                              <label>
                                Type
                                <select
                                  value={row.meal_type}
                                  onChange={(event) =>
                                    updateMeal(index, "meal_type", event.target.value)
                                  }
                                >
                                  <option value="breakfast">Breakfast</option>
                                  <option value="lunch">Lunch</option>
                                  <option value="dinner">Dinner</option>
                                  <option value="snack">Snack</option>
                                  <option value="other">Other</option>
                                </select>
                              </label>
                              <label>
                                Status
                                <select
                                  value={row.status}
                                  onChange={(event) =>
                                    updateMeal(index, "status", event.target.value)
                                  }
                                >
                                  <option value="taken">Taken</option>
                                  <option value="skipped">Not taken</option>
                                </select>
                              </label>
                              {mealLogs.length > 1 && (
                                <button
                                  type="button"
                                  className="fitness-remove-button"
                                  onClick={() =>
                                    setMealLogs((rows) =>
                                      rows.filter((_, rowIndex) => rowIndex !== index),
                                    )
                                  }
                                  aria-label="Remove meal"
                                >
                                  ×
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                        <button
                          className="button primary"
                          type="submit"
                          disabled={busy === "check-in"}
                        >
                          {busy === "check-in" ? "Saving…" : "Save today’s check-in"}
                        </button>
                      </form>
                    </section>

                    <section className="fitness-panel">
                      <div className="fitness-panel-heading">
                        <div>
                          <p className="eyebrow">PRIVATE PROGRESS</p>
                          <h3>Measurements</h3>
                        </div>
                      </div>
                      <p className="fitness-helper">
                        Optional. Visible to you and your assigned trainer—not buddies.
                      </p>
                      <form className="fitness-measurement-form" onSubmit={submitMeasurement}>
                        {[
                          ["weight_kg", "Weight (kg)"],
                          ["waist_cm", "Waist (cm)"],
                          ["hip_cm", "Hip (cm)"],
                          ["chest_cm", "Chest (cm)"],
                        ].map(([field, label]) => (
                          <label key={field}>
                            {label}
                            <input
                              type="number"
                              min="0.01"
                              step="0.01"
                              value={measurement[field]}
                              onChange={(event) =>
                                setMeasurement((current) => ({
                                  ...current,
                                  [field]: event.target.value,
                                }))
                              }
                            />
                          </label>
                        ))}
                        <button
                          className="button secondary"
                          type="submit"
                          disabled={
                            busy === "measurement" ||
                            !Object.values(measurement).some((value) => value !== "")
                          }
                        >
                          {busy === "measurement" ? "Saving…" : "Save measurement"}
                        </button>
                      </form>
                      {measurements.length > 0 && (
                        <div className="fitness-history-list">
                          <strong>Recent entries</strong>
                          {measurements.slice(0, 3).map((entry) => (
                            <div key={entry.id}>
                              <span>{entry.recorded_on}</span>
                              <span>
                                {entry.weight_kg ? `${entry.weight_kg} kg` : ""}
                                {entry.waist_cm ? ` · waist ${entry.waist_cm} cm` : ""}
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </section>

                    <section className="fitness-panel">
                      <div className="fitness-panel-heading">
                        <div>
                          <p className="eyebrow">YOUR ACTIVITY</p>
                          <h3>Recent check-ins</h3>
                        </div>
                      </div>
                      {checkIns.length === 0 ? (
                        <p className="fitness-muted">Your first check-in will show here.</p>
                      ) : (
                        <div className="fitness-history-list">
                          {checkIns.slice(0, 5).map((checkIn) => (
                            <article key={checkIn.id}>
                              <strong>{checkIn.logged_on}</strong>
                              <span>
                                {checkIn.exercise_logs.length} exercise(s) ·{" "}
                                {checkIn.meal_logs.filter((meal) => meal.status === "taken").length}/
                                {checkIn.meal_logs.length} meals marked taken
                              </span>
                              {checkIn.exercise_logs.length > 0 && (
                                <small>
                                  {checkIn.exercise_logs
                                    .map(
                                      (exercise) =>
                                        `${exercise.exercise_name}: ${exercise.sets} × ${exercise.reps_per_set ?? `${exercise.duration_minutes} min`}`,
                                    )
                                    .join(" · ")}
                                </small>
                              )}
                            </article>
                          ))}
                        </div>
                      )}
                    </section>
                  </div>
                ) : (
                  <div className="fitness-empty">
                    <strong>
                      {enrollments.some(
                        (enrollment) => enrollment.status === "pending_payment",
                      )
                        ? "Your paid program is waiting for payment confirmation."
                        : "Choose a program above to start tracking."}
                    </strong>
                    <span>Only active enrollments can submit check-ins and measurements.</span>
                  </div>
                )}
              </>
            )}
          </section>

          <section className="fitness-section fitness-buddy-section">
            <div className="fitness-section-heading">
              <div>
                <p className="eyebrow">GYM BUDDIES</p>
                <h2>Encourage each other, on your terms.</h2>
              </div>
            </div>
            <div className="fitness-buddy-grid">
              <div className="fitness-panel">
                <h3>Invite a buddy</h3>
                <p className="fitness-helper">
                  They must have an account. No progress is shared unless the owner opts in.
                </p>
                <form className="fitness-invite-form" onSubmit={sendBuddyInvite}>
                  <label>
                    Buddy’s account email
                    <input
                      type="email"
                      required
                      value={inviteEmail}
                      onChange={(event) => setInviteEmail(event.target.value)}
                      placeholder="friend@example.com"
                    />
                  </label>
                  <button
                    className="button primary"
                    type="submit"
                    disabled={busy === "buddy-invite"}
                  >
                    {busy === "buddy-invite" ? "Sending…" : "Send invitation"}
                  </button>
                </form>
              </div>
              <div className="fitness-panel">
                <h3>Your connections</h3>
                {buddies.length === 0 ? (
                  <p className="fitness-muted">Invitations and accepted buddies appear here.</p>
                ) : (
                  <div className="fitness-buddy-list">
                    {buddies.map((connection) => {
                      const summary = buddySummaries[connection.id];
                      return (
                        <article className="fitness-buddy-card" key={connection.id}>
                          <div className="fitness-buddy-card-top">
                            <div>
                              <strong>{connection.peer_email}</strong>
                              <span>{buddyLabel(connection)}</span>
                            </div>
                            {connection.status === "pending" && connection.incoming && (
                              <div className="fitness-inline-actions">
                                <button
                                  className="button secondary small"
                                  disabled={busy === `buddy-${connection.id}`}
                                  onClick={() => updateBuddy(connection, "accept")}
                                >
                                  Accept
                                </button>
                                <button
                                  className="fitness-text-button"
                                  disabled={busy === `buddy-${connection.id}`}
                                  onClick={() => updateBuddy(connection, "decline")}
                                >
                                  Decline
                                </button>
                              </div>
                            )}
                          </div>
                          {connection.status === "accepted" && (
                            <>
                              <label className="fitness-sharing-toggle">
                                <input
                                  type="checkbox"
                                  checked={connection.share_progress}
                                  onChange={(event) =>
                                    updateBuddy(connection, "sharing", {
                                      share_progress: event.target.checked,
                                    })
                                  }
                                  disabled={busy === `buddy-${connection.id}`}
                                />
                                <span>
                                  Share my program goal and 7-day check-in count
                                </span>
                              </label>
                              {connection.buddy_shares_progress && (
                                <button
                                  className="fitness-text-button"
                                  disabled={busy === `summary-${connection.id}`}
                                  onClick={() => loadBuddySummary(connection)}
                                >
                                  {busy === `summary-${connection.id}`
                                    ? "Loading…"
                                    : "View shared summary"}
                                </button>
                              )}
                              {summary && (
                                <div className="fitness-buddy-summary">
                                  <strong>{summary.display_name}</strong>
                                  {summary.programs.length === 0 ? (
                                    <span>No active program shared.</span>
                                  ) : (
                                    summary.programs.map((sharedProgram, index) => (
                                      <span key={`${sharedProgram.program_title}-${index}`}>
                                        {sharedProgram.program_title} ·{" "}
                                        {goalLabel(sharedProgram.goal)} ·{" "}
                                        {sharedProgram.check_ins_last_7_days} check-ins this week
                                      </span>
                                    ))
                                  )}
                                  <small>
                                    Shared: {summary.shared_fields.join(", ")}. No meals or measurements.
                                  </small>
                                </div>
                              )}
                            </>
                          )}
                        </article>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>
          </section>

          {trainerEnrollments.length > 0 && (
            <section className="fitness-section">
              <div className="fitness-section-heading">
                <div>
                  <p className="eyebrow">TRAINER VIEW</p>
                  <h2>Members on your programs.</h2>
                </div>
              </div>
              <div className="fitness-trainer-list">
                {trainerEnrollments.map((enrollment) => (
                  <article className="fitness-trainer-card" key={enrollment.id}>
                    <div className="fitness-trainer-member">
                      <strong>{enrollment.member_email}</strong>
                      <span>
                        {enrollment.program.title} · {enrollment.status.replaceAll("_", " ")}
                      </span>
                    </div>
                    <div className="fitness-inline-actions">
                      {enrollment.payment_status === "pending" && (
                        <button
                          className="button secondary small"
                          disabled={busy === `trainer-${enrollment.id}`}
                          onClick={() => trainerAction(enrollment, "payment")}
                        >
                          Record offline payment
                        </button>
                      )}
                      <button
                        className="fitness-text-button"
                        disabled={busy === `trainer-${enrollment.id}`}
                        onClick={() => trainerAction(enrollment, "logs")}
                      >
                        View check-ins
                      </button>
                    </div>
                    {trainerLogs[enrollment.id] && (
                      <div className="fitness-trainer-logs">
                        {trainerLogs[enrollment.id].length === 0 ? (
                          <span>No check-ins recorded yet.</span>
                        ) : (
                          trainerLogs[enrollment.id].slice(0, 5).map((checkIn) => (
                            <div key={checkIn.id}>
                              <strong>{checkIn.logged_on}</strong>
                              <span>
                                {checkIn.exercise_logs
                                  .map(
                                    (exercise) =>
                                      `${exercise.exercise_name} ${exercise.sets} × ${exercise.reps_per_set ?? `${exercise.duration_minutes} min`}`,
                                  )
                                  .join(" · ") || "No exercise entries"}
                              </span>
                              <span>
                                {checkIn.meal_logs.filter((meal) => meal.status === "taken").length}/
                                {checkIn.meal_logs.length} meals marked taken
                              </span>
                            </div>
                          ))
                        )}
                      </div>
                    )}
                  </article>
                ))}
              </div>
              <p className="fitness-helper">
                Assigned trainers and gym owners can view member logs. Buddies never receive these details.
              </p>
            </section>
          )}
        </>
      )}
    </div>
  );
}
