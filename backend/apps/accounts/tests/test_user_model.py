import uuid

import pytest
from django.contrib.auth import get_user_model


def test_custom_user_model_is_active() -> None:
    assert get_user_model()._meta.label == "accounts.User"


@pytest.mark.django_db
def test_user_has_uuid_primary_key_and_hashed_password() -> None:
    user = get_user_model().objects.create_user("cashier1", password="s3cret-pass")
    assert isinstance(user.pk, uuid.UUID)
    assert user.password != "s3cret-pass"
    assert user.check_password("s3cret-pass")
