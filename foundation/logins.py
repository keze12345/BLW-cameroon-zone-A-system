from accounts.models import User


def create_login(person, username, password):
    """Create a login for a member and link it to their record."""
    user = User.objects.create_user(
        username=username, password=password, church=person.church, role=User.Role.MEMBER,
        first_name=person.first_name, last_name=person.last_name)
    person.user = user
    person.save(update_fields=["user"])
    return user
