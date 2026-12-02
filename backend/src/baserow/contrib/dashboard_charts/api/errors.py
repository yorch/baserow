from rest_framework.status import HTTP_400_BAD_REQUEST

ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE = (
    "ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE",
    HTTP_400_BAD_REQUEST,
    "Premium attributes can't be changed on a dashboard of a template workspace.",
)
