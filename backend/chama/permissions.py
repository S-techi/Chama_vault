from rest_framework.permissions import BasePermission


class IsActiveMember(BasePermission):
    message = "Your membership is not active."

    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and u.status == "ACTIVE")


def has_flag(*flags):
    """Permission factory: active member holding ANY of the given flags."""
    class _Perm(IsActiveMember):
        message = "You do not have permission for this action."

        def has_permission(self, request, view):
            return super().has_permission(request, view) and any(getattr(request.user, f) for f in flags)
    return _Perm
