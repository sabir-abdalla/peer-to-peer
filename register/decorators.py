"""
Authorisation decorators.

The service has two kinds of actor:

* ordinary users, who may only ever see their own data, and
* administrators (``is_staff``), who may see every account and transaction and
  may create further administrators.

Django's ``login_required`` covers the first half of the rule.  The decorator
below adds the second half: an authenticated user who is *not* an administrator
receives ``403 Forbidden`` instead of a page they are not allowed to see.
"""

from __future__ import annotations

from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def admin_required(view_func):
    """
    Allow the view only for authenticated members of staff.

    Anonymous visitors are redirected to the login page; signed-in users
    without administrator rights get a 403 response.
    """

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_authenticated and request.user.is_staff):
            raise PermissionDenied("Administrator access is required.")
        return view_func(request, *args, **kwargs)

    return _wrapped
