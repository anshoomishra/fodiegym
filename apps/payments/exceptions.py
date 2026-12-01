from rest_framework import status
from rest_framework.exceptions import APIException


class PaymentProviderUnavailableAPIException(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The payment provider is not configured."
    default_code = "payment_provider_unavailable"


class PaymentProviderErrorAPIException(APIException):
    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "The payment provider could not complete the request."
    default_code = "payment_provider_error"
