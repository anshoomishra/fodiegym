"""Payment endpoint and object access rules."""

class PaymentPermissions:
    """Payment endpoint and object access rules."""

    @staticmethod
    def can_access_payment(payment, user):
        """Check if the user can access the payment."""
        if user.is_superuser:
            return True
        if payment.order and payment.order.user == user:
            return True
        return False
