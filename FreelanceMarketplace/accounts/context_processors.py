from .models import is_admin


def role(request):
    return {"user_is_admin": is_admin(request.user)}