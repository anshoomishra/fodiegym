from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.nutrition.models import MenuPortion
from apps.nutrition.selectors import get_public_menu_item
from apps.nutrition.services import calculate_meal_price

from .models import Order, OrderItem

MAX_REPEAT_DAYS = 30
MAX_ORDER_QUANTITY = 99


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

    prepared_items = []
    kitchen_ids = set()
    currency = None
    total_price = Decimal("0.00")
    for submitted_item in items:
        menu_item_id = submitted_item["menu_item"].pk
        menu_item = get_public_menu_item(menu_item_id=menu_item_id)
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
        quote = calculate_meal_price(
            menu_item=menu_item,
            portion_id=submitted_item.get("portion_id"),
            customization_ids=customization_ids,
        )
        portion_name = ""
        portion_id = submitted_item.get("portion_id")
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
        line_total = quote.total_price * quantity
        total_price += line_total
        prepared_items.append(
            {
                "menu_item": menu_item,
                "menu_item_name": menu_item.name,
                "portion_name": portion_name,
                "quantity": quantity,
                "unit_price": quote.total_price,
                "line_total": line_total,
                "unit_weight_g": quote.weight_g,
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
    kitchen_id = next(iter(kitchen_ids))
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
            total_price=total_price,
        )
        OrderItem.objects.bulk_create(
            [
                OrderItem(order=order, **item_data)
                for item_data in prepared_items
            ]
        )
        orders.append(order)
    return orders


@transaction.atomic
def repeat_order(
    *,
    source_order,
    user,
    delivery_address,
    scheduled_for,
    payment_method,
    repeat_days=1,
):
    if source_order.user_id != user.pk:
        raise ValidationError("You can only repeat your own orders.")
    if source_order.status in (
        Order.Status.CANCELLED,
        Order.Status.PENDING_PAYMENT,
    ):
        raise ValidationError("This order cannot be repeated.")

    items = [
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
    return create_orders(
        user=user,
        items=items,
        delivery_address=delivery_address,
        scheduled_for=scheduled_for,
        payment_method=payment_method,
        repeat_days=repeat_days,
        source_order=source_order,
    )
