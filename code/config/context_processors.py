from django.conf import settings


def system_name(request):
    return {
        "system_name": settings.SYSTEM_NAME,
        "system_description": settings.SYSTEM_DESCRIPTION,
    }
