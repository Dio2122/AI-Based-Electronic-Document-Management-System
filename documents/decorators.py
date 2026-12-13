from django.core.exceptions import PermissionDenied
from functools import wraps

def role_required(allowed_roles):
    """
    Implements F010: Role-Based Access Control (RBAC).
    Ensures users can only access endpoints permitted by their assigned roles.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if request.user.role in allowed_roles:
                return view_func(request, *args, **kwargs)
            else:
                # Raises a 403 Forbidden error if the user role is not in the allowed list
                raise PermissionDenied 
        return _wrapped_view
    return decorator