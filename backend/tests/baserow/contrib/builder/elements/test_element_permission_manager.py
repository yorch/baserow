import pytest


@pytest.fixture(autouse=True)
def ab_builder_user_page(data_fixture):
    """A fixture to help test Element permissions."""

    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(workspace=None)
    domain = data_fixture.create_builder_custom_domain(
        builder=builder, published_to=builder_to
    )
    public_page = data_fixture.create_builder_page(builder=builder_to)
    user_source = data_fixture.create_user_source_with_first_type(
        application=builder_to
    )
    return (user_source, builder, public_page)
