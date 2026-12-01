# FodieGym

Django modular-monolith scaffold. Domain features belong in the app that owns
them; cross-app infrastructure belongs in `common/`.

## Local development

Docker Compose starts the Django API, React portal, worker, PostGIS, and Redis.
Create a local environment file, replace the secret/password placeholders, and
build/start the services:

```powershell
Copy-Item .env.example .env
docker compose up --build
```

In another terminal, apply migrations:

```powershell
docker compose exec api python manage.py migrate
```

Run the API test suite with:

```powershell
docker compose exec api pytest
```

Registration is available at `POST /api/v1/auth/register/`; obtain and refresh
JWTs at `/api/v1/auth/token/` and `/api/v1/auth/token/refresh/`. The authenticated
profile endpoint is `/api/v1/auth/me/`; revoke the authenticated refresh token
at `POST /api/v1/auth/logout/`. Gym discovery is `GET /api/v1/gyms/`,
with optional city, price, rating, service, facility, and coordinate/radius
filters. New gyms begin pending approval; owners can view their own pending
listing while public discovery only returns active gyms. Platform staff can
approve listings in Django admin.

Nutrition APIs are under `/api/v1/nutrition/`. Partner kitchens register with
`POST /api/v1/nutrition/kitchens/`; owners can add ingredients and draft menu
items under their kitchen. Platform staff activate kitchens and verify
ingredient nutrition data in Django admin. Only active kitchens and published
menu items with verified recipe/customization ingredients appear in the public
menu. `POST /api/v1/nutrition/menu-items/{id}/quote/` calculates the current
database price, selected portion/customization nutrition, and allergens;
client-supplied prices are ignored. Quotes do not include delivery, taxes, or
checkout. Kitchen ingredient records accept `rate_per_kg`; menu management
returns the recipe's estimated ingredient cost from ingredient rates and gram
weights. This estimate is separate from the customer-facing menu price. Menu
items can be categorized and marked vegetarian, vegan, egg, non-vegetarian, or
unspecified, and assigned a fitness goal such as weight gain, weight loss,
maintenance, muscle building, or general fitness. Kitchens can enter an actual
base bowl weight with `bowl_weight_g` and override it per `MenuPortion`; if no
serving weight is entered, quotes show the scaled recipe ingredient weight as an
estimate. The recipe-weight and ingredient-cost estimates use ingredient gram
weights before cooking, not cooked net weight. The member portal presents fixed
recipes with ingredient details and supports fitness-goal filtering, portion
selection, checkout, scheduling, COD/prepaid choice, and repeat ordering.

Authenticated customers can create orders with `POST /api/v1/orders/`, list
their orders at `GET /api/v1/orders/`, retrieve one at
`GET /api/v1/orders/{public_id}/`, and repeat one at
`POST /api/v1/orders/{public_id}/repeat/`. Signed-in carts persist in the
database at `/api/v1/orders/cart/`; cart, new-order, and repeat-order previews
show the server-calculated bill before the customer confirms. Order creation
snapshots the current menu price, nutrition, allergens, portion, and
customization selections. Set `repeat_days` to create one scheduled order for
each consecutive day (up to 30 days); `scheduled_for` is the first delivery
datetime and should include the India timezone offset. Orders are limited to
one kitchen. GST is added to the menu subtotal at the configured
`GST_RATE_PERCENT` (5% by default) and the rate and amount are snapshotted on
each order; delivery charges are not included. COD orders are placed with
payment due on delivery and can be cancelled during the configured five-minute
window, after which a Celery task confirms them automatically. Prepaid orders
are paid through Razorpay before confirmation. A repeat schedule is charged once
for the sum of all deliveries. The portal opens Checkout after order creation;
members can retry unpaid schedules from order history. Cancelling an unpaid
repeat schedule cancels every delivery in that schedule. A paid delivery
cancelled within the configured window receives an automatic Razorpay refund
request; refund state is reconciled from Razorpay webhooks. Configure the
cancellation and COD confirmation windows with
`ORDER_CANCELLATION_WINDOW_MINUTES` and `ORDER_AUTO_CONFIRM_MINUTES`, and keep
the worker running for automatic COD confirmation and refunds.

Order payments use `POST /api/v1/payments/orders/{order_public_id}/create/`
to create or reuse the schedule's Razorpay order and
`POST /api/v1/payments/orders/{order_public_id}/verify/` to verify Checkout.
Configure `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and
`RAZORPAY_WEBHOOK_SECRET` in the environment. The signed webhook endpoint is
`POST /api/v1/payments/razorpay/webhook/`; subscribe it to `payment.captured`,
`payment.failed`, `refund.created`, `refund.processed`, and `refund.failed`.
Use Razorpay test credentials locally; no real charge can be made until
credentials are configured.

## Fitness programs and Gym Buddies

Published trainer-led programs are listed at `GET /api/v1/fitness/programs/`.
Active gym owners and trainers can create a program with
`POST /api/v1/fitness/programs/`, including its goal, duration, optional fee,
participant limit, and coach-authored seven-day schedule. Members enroll with
`POST /api/v1/fitness/programs/{id}/enroll/`. Free enrollments start
immediately. For paid INR plans, the member portal creates a Razorpay order at
`POST /api/v1/fitness/enrollments/{id}/create-payment/` and opens Razorpay
Checkout. The portal submits the Checkout response to
`POST /api/v1/fitness/enrollments/{id}/verify-payment/`; the API verifies the
signature and payment status with Razorpay before activating the enrollment.
The signed webhook endpoint is
`POST /api/v1/payments/razorpay/webhook/`; configure Razorpay to send the
`payment.captured` and `payment.failed` events there. Order refunds also use
`refund.created`, `refund.processed`, and `refund.failed` on this endpoint. Set
`RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, and `RAZORPAY_WEBHOOK_SECRET` in the
environment. Keep the secret values out of source control and use Razorpay
test-mode credentials for local development. Fitness plans in currencies other
than INR cannot be paid through this integration.

Trainers, gym owners, and administrators can still record off-platform
payments at `POST /api/v1/fitness/trainer/enrollments/{id}/confirm-payment/`.
If Razorpay captures a payment after the enrollment has already been cancelled
or activated through another method, the payment attempt is flagged as requiring
a refund; refunds are handled manually and are not initiated by this service.

Members can view their enrollments at `GET /api/v1/fitness/enrollments/`, submit
one daily workout and meal-adherence check-in at
`POST /api/v1/fitness/enrollments/{id}/check-ins/`, record optional body
measurements at `POST /api/v1/fitness/enrollments/{id}/measurements/`, and
retrieve history with `GET` on those same subresources. Workout entries support
sets, repetitions, duration, and optional weight. Meal logs may reference a
menu item or use a member-entered meal name; free-text meal logs do not have
nutrition values.

`GET /api/v1/fitness/enrollments/{id}/schedule/` prepares the next day from the
trainer-authored weekly schedule. It adds a short note based on the previous
day's recorded exercise and meal adherence; it does not change trainer-set
targets, invent nutrition facts, or provide medical advice. If the trainer has
not defined a schedule day, the API reports that instead of inventing one.

Buddy invitations use `POST /api/v1/fitness/buddies/`; the invited member can
accept or decline at `/api/v1/fitness/buddies/{id}/accept/` or
`/decline/`. Accepted buddies see no progress by default. A member can
independently opt in to share their program goal and seven-day check-in count
with `PATCH /api/v1/fitness/buddies/{id}/sharing/`; the corresponding
`/summary/` endpoint never includes meal logs or body measurements. Assigned
trainers and gym owners can inspect program member check-ins and measurements
through `/api/v1/fitness/trainer/enrollments/{id}/check-ins/` and
`/measurements/`. Members can use the feature in the portal at `/fitness`.
The current local Compose database also contains a clearly labeled demo gym,
a free muscle-building program, and a paid test program for trying both
enrollment paths; these records are local test data, not production fixtures.

All concrete models in the accounts, gyms, fitness, nutrition, orders, and
payments apps are available in Django admin. Admin lists support filtering and search, and
related gym facilities/services, program schedules and exercise targets, menu
recipes/portions/customizations, and order items can be managed or inspected
from their parent records. Staff can verify ingredient nutrition and publish
or archive menu items with the corresponding admin actions. Fitness payment
confirmation is available as an enrollment admin action. Order item and bill
snapshots are read-only; order status and payment status are manageable, but
unpaid prepaid orders cannot be advanced to confirmed or later states.
Celery task results are also stored in the database and available from the
admin's **Task results** list, including queued, started, retrying, successful,
and failed tasks. Task arguments are not stored in the extended result metadata.

The portal is available at <http://localhost:5173> and the Django API at
<http://localhost:8000>. The portal separates meal discovery (`/menu`), cart and
checkout (`/cart`), order history (`/orders`), and training (`/fitness`) while
preserving the cart during in-app navigation. PostGIS data persists in a named
volume. Stop the services with `docker compose down`; to remove the local
database data as well, run `docker compose down --volumes`. The credentials in
`.env.example` are for local development only.

## Production images

The backend Dockerfile has separate development and production targets. The
production target runs non-root Gunicorn workers through WSGI, collects static
files into WhiteNoise, and never starts Django's development server. The portal
image builds the pinned React dependencies and serves the production bundle
from non-root Nginx. Direct Python and JavaScript dependencies are pinned;
`portal/package-lock.json` locks the frontend dependency tree.

Production Compose expects externally managed PostGIS and Redis services. Set
`DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DB_NAME`, `DB_USER`,
`DB_PASSWORD`, `DB_HOST`, and `CELERY_BROKER_URL` in the deployment
environment (for example, copy `.env.production.example` to `.env.production`
and replace every placeholder), then run:

```powershell
docker compose --env-file .env.production -f compose.production.yaml build
docker compose --env-file .env.production -f compose.production.yaml run --rm api python manage.py migrate
docker compose --env-file .env.production -f compose.production.yaml up -d
```

The portal is exposed on port 8080 by default (`PORTAL_PORT` can override it).
Place it behind a trusted TLS-terminating reverse proxy that overwrites
`X-Forwarded-Proto`; production Django settings use that header for HTTPS
redirects. No production credentials are stored in the image.

Settings are split into `config.settings.local`, `config.settings.staging`, and
`config.settings.production`. Local development requires PostGIS through
Compose; SQLite is not used for GIS-backed tests.

## Layout

- `apps/`: business capabilities, kept as Django apps in one deployable.
- `common/`: shared cross-cutting utilities.
- `config/`: environment-specific settings and ASGI, WSGI, URL, and Celery setup.
- `portal/`: React/Vite member and gym management portal.
- `tests/`: factories and API, service, and security test packages.

Each business app keeps the same layer boundaries:

- `models.py`: persisted domain state and relationships.
- `serializers.py`: API input validation and output representation (Django REST
  Framework).
- `views.py`: HTTP orchestration and response handling; keep business rules out.
- `services.py`: business operations such as `create_gym()` or `create_order()`.
  Wrap critical multi-write operations in `transaction.atomic()`.
- `selectors.py`: read-only query and retrieval functions.
- `permissions.py`: access-control rules for the app's endpoints and objects.
- `tasks.py`: asynchronous work delegated to Celery.
- `tests.py`: app-specific model, service, API, and permission tests.

Accounts, gyms, nutrition catalog/quotes, and the initial order/repeat-order
flow are implemented. Payment-gateway integration, automatic scheduled-order
dispatch, subscriptions, AI integration, media uploads, and other domains
remain for later implementation phases.
