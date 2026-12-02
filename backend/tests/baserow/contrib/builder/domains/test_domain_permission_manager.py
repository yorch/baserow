import pytest

from baserow.contrib.builder.domains.permission_manager import (
    AllowBuilderPreviewPermissionManagerType,
)
from baserow.contrib.builder.elements.operations import (
    ReadElementOperationType,
)
from baserow.contrib.builder.preview import BuilderPreviewActor
from baserow.core.exceptions import PermissionDenied
from baserow.core.types import PermissionCheck


@pytest.mark.django_db
def test_builder_preview_actor_can_only_read_elements_from_its_builder(data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    other_builder = data_fixture.create_builder_application(user=user)
    element = data_fixture.create_builder_heading_element(
        page=data_fixture.create_builder_page(builder=builder)
    )
    other_element = data_fixture.create_builder_heading_element(
        page=data_fixture.create_builder_page(builder=other_builder)
    )
    actor = BuilderPreviewActor(
        builder_id=builder.id,
        workspace_id=builder.workspace_id,
        grant_id=1,
        issued_by_user_id=user.id,
    )
    allowed_check = PermissionCheck(actor, ReadElementOperationType.type, element)
    denied_check = PermissionCheck(actor, ReadElementOperationType.type, other_element)

    result = AllowBuilderPreviewPermissionManagerType().check_multiple_permissions(
        [allowed_check, denied_check], builder.workspace
    )

    assert result[allowed_check] is True
    assert isinstance(result[denied_check], PermissionDenied)
