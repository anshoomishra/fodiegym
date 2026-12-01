from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from uuid import uuid4

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.nutrition.models import MenuPortion
from apps.nutrition.selectors import get_public_menu_item
from apps.nutrition.services import calculate_meal_price

from .models import Cart, CartItem, Order, OrderItem

MAX_REPEAT_DAYS = 30
MAX_ORDER_QUANTITY = 99
MAX_ORDER_LINES = 20
CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def _money(amount):
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def _bill_for(subtotal, repeat_days):
    subtotal = _money(subtotal)
    rate = settings.GST_RATE_PERCENT
    tax_amount = _money(subtotal * rate / Decimal("100"))
    total = _money(subtotal + tax_amount)
    return {
        "subtotal": subtotal,
        "tax_rate_percent": rate,
        "tax_amount": tax_amount,
        "total_price": total,
        "repeat_days": repeat_days,
        "schedule_subtotal": _money(subtotal * repeat_days),
        "schedule_tax_amount": _money(tax_amount * repeat_days),
        "schedule_total": _money(total * repeat_days),
    }


def _prepare_order_items(items):
    if not items:
        raise ValidationError("At least one menu item is required.")
    prepared_items = []
    kitchen_ids = set()
    currency = None
    subtotal = ZERO

    for submitted_item in items:
        menu_item = get_public_menu_item(
            menu_item_id=submitted_item["menu_item"].pk,
        )
        if menu_item is None:
            raise ValidationError("A selected menu item is not available.")

        quantity = submitted_item["quantity"]
        if not 1 <= quantity <= MAX_ORDER_QUANTITY:
            raise ValidationError(
                f"Each menu item quantity must be between 1 and {MAX_ORDER_QUANTITY}."
            )
        kitchen_ids.add(menu_item.kitchen_id)
        if currency is None:
            currency = menu_item.currency
        elif currency != menu_item.currency:
            raise ValidationError("An order cannot mix currencies.")

        customization_ids = submitted_item.get("customization_ids", [])
        portion_id = submitted_item.get("portion_id")
        quote = calculate_meal_price(
            menu_item=menu_item,
            portion_id=portion_id,
            customization_ids=customization_ids,
        )
        portion_name = ""
        if portion_id is not None:
            try:
                portion_name = MenuPortion.objects.values_list(
                    "name",
                    flat=True,
                ).get(
                    pk=portion_id,
                    menu_item=menu_item,
                    is_available=True,
                )
            except MenuPortion.DoesNotExist as exc:
                raise ValidationError(
                    "The selected portion is no longer available."
                ) from exc
        customization_names = [
            option.name
            for option in menu_item.customizations.all()
            if option.pk in customization_ids
        ]
        line_total = _money(quote.total_price * quantity)
        subtotal += line_total
        prepared_items.append(
            {
                "menu_item": menu_item,
                "menu_item_id": menu_item.pk,
                "menu_item_name": menu_item.name,
                "kitchen_id": menu_item.kitchen_id,
                "kitchen_name": menu_item.kitchen.name,
                "portion_name": portion_name,
                "quantity": quantity,
                "unit_price": quote.total_price,
                "line_total": line_total,
                "unit_weight_g": quote.weight_g,
                "weight_is_estimated": quote.weight_is_estimated,
                "nutrition_snapshot": {
                    name: str(value) for name, value in quote.nutrition.items()
                },
                "allergens_snapshot": list(quote.allergens),
                "selections_snapshot": {
                    "portion_id": portion_id,
                    "customization_ids": list(customization_ids),
                    "customization_names": customization_names,
                },
            }
        )

    if len(kitchen_ids) != 1:
        raise ValidationError("An order can contain items from only one kitchen.")
    return prepared_items, next(iter(kitchen_ids)), currency, _money(subtotal)


def _preview_payload(prepared_items, subtotal, repeat_days, currency):
    bill = _bill_for(subtotal, repeat_days)
    return {
        "items": [
            {
                "menu_item_id": item["menu_item_id"],
                "menu_item_name": item["menu_item_name"],
                "portion_name": item["portion_name"],
                "quantity": item["quantity"],
                "unit_price": item["unit_price"],
                "line_subtotal": item["line_total"],
            }
            for item in prepared_items
        ],
        "currency": currency,
        **bill,
    }


def preview_order(*, items, repeat_days=1):
    if not 1 <= repeat_days <= MAX_REPEAT_DAYS:
        raise ValidationError(
            f"repeat_days must be between 1 and {MAX_REPEAT_DAYS}."
        )
    prepared_items, _, currency, subtotal = _prepare_order_items(items)
    return _preview_payload(prepared_items, subtotal, repeat_days, currency)


def _schedule_auto_confirmation(order):
    from .tasks import auto_confirm_order

    auto_confirm_order.apply_async(
        args=(str(order.public_id),),
        countdown=settings.ORDER_AUTO_CONFIRM_MINUTES * 60,
    )


@transaction.atomic
def create_orders(
    *,
    user,
    items,
    delivery_address,
    scheduled_for,
    payment_method,
    repeat_days=1,
    source_order=None,
    expected_total=None,
):
    if not 1 <= repeat_days <= MAX_REPEAT_DAYS:
        raise ValidationError(
            f"repeat_days must be between 1 and {MAX_REPEAT_DAYS}."
        )
    if scheduled_for <= timezone.now():
        raise ValidationError("The scheduled delivery time must be in the future.")
    if not delivery_address.strip():
        raise ValidationError("A delivery address is required.")
    if not items:
        raise ValidationError("At least one menu item is required.")
    if payment_method not in Order.PaymentMethod.values:
        raise ValidationError("Choose prepaid or cash on delivery.")

    prepared_items, kitchen_id, currency, subtotal = _prepare_order_items(items)
    bill = _bill_for(subtotal, repeat_days)
    if expected_total is not None and _money(expected_total) != bill["total_price"]:
        raise ValidationError(
            "The bill changed since your review. Review the updated bill before confirming."
        )

    repeat_group = uuid4() if repeat_days > 1 else None
    is_prepaid = payment_method == Order.PaymentMethod.PREPAID
    status = (
        Order.Status.PENDING_PAYMENT if is_prepaid else Order.Status.PLACED
    )
    payment_status = (
        Order.PaymentStatus.PENDING if is_prepaid else Order.PaymentStatus.DUE
    )

    orders = []
    for day_offset in range(repeat_days):
        order = Order.objects.create(
            user=user,
            kitchen_id=kitchen_id,
            repeat_group=repeat_group,
            source_order=source_order,
            status=status,
            payment_method=payment_method,
            payment_status=payment_status,
            delivery_address=delivery_address.strip(),
            scheduled_for=scheduled_for + timedelta(days=day_offset),
            currency=currency,
            subtotal=bill["subtotal"],
            tax_rate_percent=bill["tax_rate_percent"],
            tax_amount=bill["tax_amount"],
            total_price=bill["total_price"],
        )
        OrderItem.objects.bulk_create(
            [
                OrderItem(
                    order=order,
                    **{
                        key: value
                        for key, value in item_data.items()
                        if key not in {"menu_item_id", "kitchen_id", "kitchen_name"}
                    },
                )
                for item_data in prepared_items
            ]
        )
        orders.append(order)
        if not is_prepaid:
            transaction.on_commit(
                lambda order=order: _schedule_auto_confirmation(order),
            )
    return orders


def _repeat_items(source_order):
    if source_order.status in (
        Order.Status.CANCELLED,
        Order.Status.PENDING_PAYMENT,
    ):
        raise ValidationError("This order cannot be repeated.")
    return [
        {
            "menu_item": item.menu_item,
            "quantity": item.quantity,
            "portion_id": item.selections_snapshot.get("portion_id"),
            "customization_ids": item.selections_snapshot.get(
                "customization_ids",
                [],
            ),
        }
        for item in source_order.items.select_related("menu_item")
    ]


@transaction.atomic
def preview_repeat_order(*, source_order, user, repeat_days=1):
    if source_order.user_id != user.pk:
        raise ValidationError("You can only repeat your own orders.")
    return preview_order(
        items=_repeat_items(source_order),
        repeat_days=repeat_days,
    )


@transaction.atomic
def repeat_order(
    *,
    source_order,
    user,
    delivery_address,
    scheduled_for,
    payment_method,
    repeat_days=1,
    expected_total=None,
):
    if source_order.user_id != user.pk:
        raise ValidationError("You can only repeat your own orders.")

    return create_orders(
        user=user,
        items=_repeat_items(source_order),
        delivery_address=delivery_address,
        scheduled_for=scheduled_for,
        payment_method=payment_method,
        repeat_days=repeat_days,
        source_order=source_order,
        expected_total=expected_total,
    )


def get_cart(*, user):
    cart = Cart.objects.filter(user=user).first()
    if cart is None:
        return {
            "items": [],
            "all_available": True,
            "subtotal": ZERO,
            "tax_rate_percent": settings.GST_RATE_PERCENT,
            "tax_amount": ZERO,
            "total_price": ZERO,
            "currency": "INR",
        }

    items = []
    subtotal = ZERO
    currency = None
    for cart_item in cart.items.select_related(
        "menu_item__kitchen",
        "portion",
    ):
        menu_item = get_public_menu_item(menu_item_id=cart_item.menu_item_id)
        if menu_item is None:
            items.append(
                {
                    "id": cart_item.pk,
                    "menu_item_id": cart_item.menu_item_id,
                    "menu_item_name": cart_item.menu_item.name,
                    "kitchen_id": cart_item.menu_item.kitchen_id,
                    "kitchen_name": cart_item.menu_item.kitchen.name,
                    "portion_id": cart_item.portion_id,
                    "portion_name": cart_item.portion.name if cart_item.portion_id else "",
                    "quantity": cart_item.quantity,
                    "available": False,
                    "unit_price": None,
                    "line_subtotal": None,
                    "unit_weight_g": None,
                    "weight_is_estimated": None,
                    "currency": cart_item.menu_item.currency,
                }
            )
            continue

        try:
            quote = calculate_meal_price(
                menu_item=menu_item,
                portion_id=cart_item.portion_id,
            )
        except ValidationError:
            quote = None

        if quote is None:
            items.append(
                {
                    "id": cart_item.pk,
                    "menu_item_id": menu_item.pk,
                    "menu_item_name": menu_item.name,
                    "kitchen_id": menu_item.kitchen_id,
                    "kitchen_name": menu_item.kitchen.name,
                    "portion_id": cart_item.portion_id,
                    "portion_name": cart_item.portion.name if cart_item.portion_id else "",
                    "quantity": cart_item.quantity,
                    "available": False,
                    "unit_price": None,
                    "line_subtotal": None,
                    "unit_weight_g": None,
                    "weight_is_estimated": None,
                    "currency": menu_item.currency,
                }
            )
            continue

        line_subtotal = _money(quote.total_price * cart_item.quantity)
        subtotal += line_subtotal
        currency = menu_item.currency if currency is None else currency
        items.append(
            {
                "id": cart_item.pk,
                "menu_item_id": menu_item.pk,
                "menu_item_name": menu_item.name,
                "kitchen_id": menu_item.kitchen_id,
                "kitchen_name": menu_item.kitchen.name,
                "portion_id": cart_item.portion_id,
                "portion_name": cart_item.portion.name if cart_item.portion_id else "",
                "quantity": cart_item.quantity,
                "available": True,
                "unit_price": quote.total_price,
                "line_subtotal": line_subtotal,
                "unit_weight_g": quote.weight_g,
                "weight_is_estimated": quote.weight_is_estimated,
                "currency": menu_item.currency,
            }
        )

    bill = _bill_for(subtotal, 1)
    return {
        "items": items,
        "currency": currency or "INR",
        "all_available": all(item["available"] for item in items),
        **bill,
    }


@transaction.atomic
def set_cart_item(*, user, menu_item_id, quantity, portion_id=None):
    if not 1 <= quantity <= MAX_ORDER_QUANTITY:
        raise ValidationError(
            f"Cart quantity must be between 1 and {MAX_ORDER_QUANTITY}."
        )
    menu_item = get_public_menu_item(menu_item_id=menu_item_id)
    if menu_item is None:
        raise ValidationError("This menu item is not available.")
    quote = calculate_meal_price(menu_item=menu_item, portion_id=portion_id)
    portion = None
    if portion_id is not None:
        portion = MenuPortion.objects.get(
            pk=portion_id,
            menu_item=menu_item,
            is_available=True,
        )

    cart, _ = Cart.objects.select_for_update().get_or_create(user=user)
    current_kitchens = set(
        cart.items.values_list("menu_item__kitchen_id", flat=True).distinct(),
    )
    if current_kitchens and current_kitchens != {menu_item.kitchen_id}:
        raise ValidationError("A cart can contain items from only one kitchen.")

    filters = {
        "cart": cart,
        "menu_item": menu_item,
        "portion": portion,
    }
    cart_item = CartItem.objects.filter(**filters).first()
    if cart_item is None:
        if cart.items.count() >= MAX_ORDER_LINES:
            raise ValidationError(
                f"A cart can contain at most {MAX_ORDER_LINES} menu lines."
            )
        CartItem.objects.create(**filters, quantity=quantity)
    else:
        cart_item.quantity = quantity
        cart_item.save(update_fields=("quantity", "updated_at"))
    return quote


@transaction.atomic
def update_cart_item_quantity(*, user, item_id, quantity):
    if not 1 <= quantity <= MAX_ORDER_QUANTITY:
        raise ValidationError(
            f"Cart quantity must be between 1 and {MAX_ORDER_QUANTITY}."
        )
    try:
        cart_item = CartItem.objects.select_for_update().get(
            pk=item_id,
            cart__user=user,
        )
    except CartItem.DoesNotExist as exc:
        raise ValidationError("Cart item not found.") from exc
    cart_item.quantity = quantity
    cart_item.save(update_fields=("quantity", "updated_at"))


@transaction.atomic
def remove_cart_item(*, user, item_id):
    CartItem.objects.filter(pk=item_id, cart__user=user).delete()


@transaction.atomic
def clear_cart(*, user):
    CartItem.objects.filter(cart__user=user).delete()


def order_cancellation_deadline(order):
    return order.created_at + timedelta(
        minutes=settings.ORDER_CANCELLATION_WINDOW_MINUTES,
    )


def order_can_be_cancelled(order, *, now=None):
    now = now or timezone.now()
    return (
        (
            order.status == Order.Status.PLACED
            and order.payment_method == Order.PaymentMethod.COD
        )
        or (
            order.status == Order.Status.PENDING_PAYMENT
            and order.payment_method == Order.PaymentMethod.PREPAID
        )
        or (
            order.status == Order.Status.CONFIRMED
            and order.payment_method == Order.PaymentMethod.PREPAID
            and order.payment_status == Order.PaymentStatus.PAID
        )
    ) and now < order_cancellation_deadline(order)


@transaction.atomic
def confirm_order(*, public_id):
    order = Order.objects.select_for_update().get(public_id=public_id)
    if (
        order.status != Order.Status.PLACED
        or order.payment_method != Order.PaymentMethod.COD
        or timezone.now() < order_cancellation_deadline(order)
    ):
        return False
    order.status = Order.Status.CONFIRMED
    order.confirmed_at = timezone.now()
    order.save(update_fields=("status", "confirmed_at", "updated_at"))
    return True


@transaction.atomic
def cancel_order(*, user, public_id):
    order = Order.objects.filter(
        user=user,
        public_id=public_id,
    ).first()
    if order is None:
        return None, False
    schedule = None
    if (
        order.payment_method == Order.PaymentMethod.PREPAID
        and order.status == Order.Status.PENDING_PAYMENT
        and order.repeat_group
    ):
        schedule = list(
            Order.objects.select_for_update()
            .filter(user=user, repeat_group=order.repeat_group)
            .order_by("pk")
        )
        order = next(item for item in schedule if item.pk == order.pk)
    else:
        order = Order.objects.select_for_update().get(pk=order.pk)
    if not order_can_be_cancelled(order):
        if (
            order.status == Order.Status.PLACED
            and timezone.now() >= order_cancellation_deadline(order)
        ):
            order.status = Order.Status.CONFIRMED
            order.confirmed_at = timezone.now()
            order.save(update_fields=("status", "confirmed_at", "updated_at"))
        return order, False

    now = timezone.now()
    if (
        order.payment_method == Order.PaymentMethod.PREPAID
        and order.status == Order.Status.PENDING_PAYMENT
    ):
        from apps.payments.models import OrderPaymentAttempt

        schedule = schedule or [order]
        schedule_ids = [item.pk for item in schedule]
        Order.objects.filter(pk__in=schedule_ids).update(
            status=Order.Status.CANCELLED,
            payment_status=Order.PaymentStatus.CANCELLED,
            cancelled_at=now,
            updated_at=now,
        )
        attempt_ids = OrderPaymentAttempt.objects.filter(
            orders__in=schedule,
            status=OrderPaymentAttempt.Status.CREATED,
        ).values_list("pk", flat=True).distinct()
        (
            OrderPaymentAttempt.objects.select_for_update()
            .filter(pk__in=attempt_ids)
            .update(
                status=OrderPaymentAttempt.Status.CANCELLED,
                updated_at=now,
            )
        )
        order.status = Order.Status.CANCELLED
        order.payment_status = Order.PaymentStatus.CANCELLED
        order.cancelled_at = now
        return order, True

    if (
        order.payment_method == Order.PaymentMethod.PREPAID
        and order.payment_status == Order.PaymentStatus.PAID
    ):
        from apps.payments.models import OrderPaymentAttempt
        from apps.payments.services import queue_order_refund

        payment_attempt = (
            OrderPaymentAttempt.objects.select_for_update()
            .filter(
                orders=order,
                status__in=(
                    OrderPaymentAttempt.Status.PAID,
                    OrderPaymentAttempt.Status.REFUND_PENDING,
                    OrderPaymentAttempt.Status.REFUND_REQUIRED,
                ),
            )
            .exclude(razorpay_payment_id__isnull=True)
            .order_by("created_at")
            .first()
        )
        if payment_attempt is None:
            return order, False
        order.status = Order.Status.CANCELLED
        order.payment_status = Order.PaymentStatus.REFUND_PENDING
        order.cancelled_at = now
        order.save(
            update_fields=("status", "payment_status", "cancelled_at", "updated_at"),
        )
        queue_order_refund(
            payment_attempt=payment_attempt,
            orders=[order],
            amount_paise=int(order.total_price * 100),
        )
        return order, True

    order.status = Order.Status.CANCELLED
    order.payment_status = Order.PaymentStatus.CANCELLED
    order.cancelled_at = now
    order.save(
        update_fields=("status", "payment_status", "cancelled_at", "updated_at"),
    )
    return order, True
