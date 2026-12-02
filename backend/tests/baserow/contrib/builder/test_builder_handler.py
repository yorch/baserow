from unittest.mock import MagicMock

from django.contrib.auth import get_user_model

import pytest
from faker import Faker

from baserow.contrib.builder.handler import (
    USED_PROPERTIES_CACHE_KEY_PREFIX,
    BuilderHandler,
)
from baserow.core.exceptions import ApplicationDoesNotExist
from baserow.core.user_sources.user_source_user import UserSourceUser

fake = Faker()
User = get_user_model()


def fake_user_source_user(role: str = "") -> UserSourceUser:
    user_source = MagicMock()
    original_user = MagicMock()
    return UserSourceUser(
        user_source, original_user, 123, fake.name(), fake.email(), role=role
    )


@pytest.mark.django_db
def test_get_builder(data_fixture):
    builder = data_fixture.create_builder_application()
    assert BuilderHandler().get_builder(builder.id).id == builder.id


@pytest.mark.django_db
def test_get_builder_does_not_exist(data_fixture):
    with pytest.raises(ApplicationDoesNotExist):
        BuilderHandler().get_builder(9999)


@pytest.mark.django_db(transaction=True)
def test_get_builder_select_related_theme_config(
    data_fixture, django_assert_num_queries
):
    builder = data_fixture.create_builder_application()
    builder.colorthemeconfigblock
    builder.typographythemeconfigblock
    builder.buttonthemeconfigblock

    builder = BuilderHandler().get_builder(builder.id)

    with django_assert_num_queries(0):
        builder.colorthemeconfigblock.id
        builder.typographythemeconfigblock.id
        builder.buttonthemeconfigblock.id


@pytest.mark.parametrize(
    "user,expected_cache_key",
    [
        # An anonymous User.
        (
            MagicMock(is_anonymous=True, spec=["is_anonymous"]),
            f"{USED_PROPERTIES_CACHE_KEY_PREFIX}_100",
        ),
        # An authenticated User with no role attribute must be keyed apart from
        # the anonymous one (and must not raise on the missing attribute).
        (
            MagicMock(is_anonymous=False, spec=["is_anonymous"]),
            f"{USED_PROPERTIES_CACHE_KEY_PREFIX}_100_auth_",
        ),
        # A UserSourceUser, with no role.
        (
            fake_user_source_user(role=""),
            f"{USED_PROPERTIES_CACHE_KEY_PREFIX}_100_auth_",
        ),
        # A UserSourceUser, with a role.
        (
            fake_user_source_user(role="admin"),
            f"{USED_PROPERTIES_CACHE_KEY_PREFIX}_100_auth_admin",
        ),
    ],
)
def test_get_builder_used_properties_cache_key_returned_expected_cache_key(
    user, expected_cache_key
):
    assert (
        BuilderHandler().get_builder_used_properties_cache_key(user, MagicMock(id=100))
        == expected_cache_key
    )


@pytest.mark.django_db
def test_builder_get_published_applications(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)

    # A builder with no domains.
    data_fixture.create_builder_application(workspace=workspace)
    assert BuilderHandler().get_published_applications(workspace=workspace).count() == 0

    # A builder with a domain, but it hasn't been published to.
    builder_with_unpublished_domains = data_fixture.create_builder_application(
        workspace=workspace
    )
    data_fixture.create_builder_custom_domain(
        builder=builder_with_unpublished_domains, published_to=None
    )
    assert BuilderHandler().get_published_applications(workspace=workspace).count() == 0

    # A builder with a published domain.
    builder_with_published_domains = data_fixture.create_builder_application(
        workspace=workspace
    )
    published_builder = data_fixture.create_builder_application(workspace=None)
    data_fixture.create_builder_custom_domain(
        builder=builder_with_published_domains, published_to=published_builder
    )
    data_fixture.create_builder_custom_domain(
        builder=builder_with_published_domains, published_to=None
    )
    qs = BuilderHandler().get_published_applications(workspace=workspace)
    assert qs.contains(builder_with_published_domains)
    assert qs.count() == 1
