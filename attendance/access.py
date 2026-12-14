from partnership.access import Scope

USHERS = "Ushers"


def is_usher(user):
    return user.is_authenticated and user.groups.filter(name=USHERS).exists()


def uses_attendance(user):
    scope = Scope(user)
    return bool(scope.church) and (scope.is_admin or scope.is_head or is_usher(user))
