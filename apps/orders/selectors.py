from .models import Order


def list_user_orders(*, user):
    return (
        Order.objects.filter(user=user)
        .select_related("kitchen", "source_order")
        .prefetch_related("items")
    )


def get_user_order(*, user, public_id):
    return list_user_orders(user=user).filter(public_id=public_id).first()
