from typing import List

from django.contrib.contenttypes.models import ContentType

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from baserow.api.mixins import UnknownFieldRaisesExceptionSerializerMixin
from baserow.api.workspaces.invitation_links.serializers import (
    InvitationLinkPasswordField,
)
from baserow.core.models import User, WorkspaceInvitationLink

from ..constants import TEAM_SUBJECT_TYPE, USER_SUBJECT_TYPE
from ..handler import RoleAssignmentHandler
from ..models import (
    RoleAssignment,
    Team,
    TeamSubject,
    WorkspaceScopedInvitation,
    WorkspaceTeamInvitation,
)
from ..roles import CachedRole, role_cache

SUBJECT_TYPES = [USER_SUBJECT_TYPE, TEAM_SUBJECT_TYPE]


class RoleField(serializers.CharField):
    """
    Accepts the uid of a role that isn't hidden and turns it into the cached role.
    Unknown or hidden roles raise `RoleNotExist`, which the views map to an error.
    When the serializer context has a `workspace`, a role that only exists in another
    workspace is refused too. The handlers check this again for every assignment.
    """

    default_error_messages = {}

    def to_internal_value(self, data) -> CachedRole:
        uid = super().to_internal_value(data)
        return RoleAssignmentHandler().get_assignable_role_by_uid(
            uid, self.context.get("workspace")
        )

    def to_representation(self, value) -> str:
        return value.uid if isinstance(value, CachedRole) else str(value)


# ------------------------------------------------------------------------------------
# Roles


class RoleAssignmentSerializer(serializers.ModelSerializer):
    role = serializers.SerializerMethodField()
    subject_type = serializers.SerializerMethodField()
    scope_type = serializers.SerializerMethodField()

    class Meta:
        model = RoleAssignment
        fields = ("id", "subject_id", "subject_type", "role", "scope_id", "scope_type")

    @extend_schema_field(OpenApiTypes.STR)
    def get_role(self, instance) -> str:
        return role_cache.by_id(instance.role_id).uid

    @extend_schema_field(OpenApiTypes.STR)
    def get_subject_type(self, instance) -> str:
        return RoleAssignmentHandler()._subject_type_name_of_content_type(
            instance.subject_type
        )

    @extend_schema_field(OpenApiTypes.STR)
    def get_scope_type(self, instance) -> str:
        return RoleAssignmentHandler()._scope_type_name_of_content_type(
            instance.scope_type
        )


class CreateRoleAssignmentSerializer(serializers.Serializer):
    subject_id = serializers.IntegerField(min_value=1)
    subject_type = serializers.ChoiceField(choices=SUBJECT_TYPES)
    role = RoleField(required=False, allow_null=True, default=None)
    scope_id = serializers.IntegerField(min_value=1)
    scope_type = serializers.CharField()


class BatchCreateRoleAssignmentSerializer(serializers.Serializer):
    items = CreateRoleAssignmentSerializer(many=True)


class ScopeQuerySerializer(serializers.Serializer):
    scope_id = serializers.IntegerField(min_value=1)
    scope_type = serializers.CharField()


class SubjectRoleAssignmentsQuerySerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(choices=SUBJECT_TYPES)
    subject_id = serializers.IntegerField(min_value=1)
    limit = serializers.IntegerField(min_value=1, max_value=100, default=10)
    offset = serializers.IntegerField(min_value=0, default=0)


class ScopeReferenceSerializer(serializers.Serializer):
    scope_type = serializers.CharField()
    scope_id = serializers.IntegerField()
    name = serializers.CharField()


class SubjectRoleAssignmentItemSerializer(ScopeReferenceSerializer):
    type = serializers.CharField(allow_null=True)
    parents = ScopeReferenceSerializer(many=True)
    role = serializers.CharField()
    locked_by = ScopeReferenceSerializer(allow_null=True)


class SubjectRoleAssignmentsPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = SubjectRoleAssignmentItemSerializer(many=True)


class TeamReferenceSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()


class EffectiveAccessSerializer(serializers.Serializer):
    subject_type = serializers.CharField()
    subject_id = serializers.IntegerField()
    user_type = serializers.CharField(allow_null=True)
    role = serializers.CharField()
    source_scope_type = serializers.CharField()
    source_scope_id = serializers.IntegerField()
    through_teams = serializers.BooleanField()
    teams = TeamReferenceSerializer(many=True)


class ScopedInvitationSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="invitation.email", read_only=True)
    role = serializers.SerializerMethodField()
    scope_type = serializers.SerializerMethodField()
    invitation_id = serializers.IntegerField(read_only=True)
    created_on = serializers.DateTimeField(read_only=True)

    class Meta:
        model = WorkspaceScopedInvitation
        fields = (
            "id",
            "invitation_id",
            "email",
            "role",
            "scope_id",
            "scope_type",
            "created_on",
        )

    @extend_schema_field(OpenApiTypes.STR)
    def get_role(self, instance) -> str:
        return role_cache.by_id(instance.role_id).uid

    @extend_schema_field(OpenApiTypes.STR)
    def get_scope_type(self, instance) -> str:
        return RoleAssignmentHandler()._scope_type_name_of_content_type(
            instance.scope_type
        )


class CreateScopedInvitationSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = RoleField()
    scope_id = serializers.IntegerField(min_value=1)
    scope_type = serializers.CharField()
    captcha_token = serializers.CharField(required=False, allow_blank=True)


class UpdateScopedInvitationSerializer(serializers.Serializer):
    role = RoleField()


class ScopedInvitationLinkSerializer(serializers.ModelSerializer):
    scope_type = serializers.SerializerMethodField()
    has_password = serializers.BooleanField(read_only=True)

    class Meta:
        model = WorkspaceInvitationLink
        fields = (
            "id",
            "workspace",
            "name",
            "slug",
            "permissions",
            "scope_id",
            "scope_type",
            "has_password",
            "created_on",
        )
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.STR)
    def get_scope_type(self, instance) -> str:
        return RoleAssignmentHandler()._scope_type_name_of_content_type(
            instance.scope_type
        )


class CreateScopedInvitationLinkSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    permissions = RoleField()
    scope_id = serializers.IntegerField(min_value=1)
    scope_type = serializers.CharField()


class UpdateScopedInvitationLinkSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    permissions = RoleField(required=False)
    password = InvitationLinkPasswordField()


# ------------------------------------------------------------------------------------
# Teams


class TeamSubjectInputSerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(
        choices=[USER_SUBJECT_TYPE], default=USER_SUBJECT_TYPE
    )
    subject_id = serializers.IntegerField(min_value=1, required=False)
    subject_user_email = serializers.EmailField(required=False)


class TeamSubjectSampleSerializer(serializers.Serializer):
    subject_id = serializers.IntegerField()
    subject_type = serializers.CharField()
    subject_label = serializers.CharField()
    user_type = serializers.CharField(allow_null=True)
    team_subject_id = serializers.IntegerField()


class TeamSerializer(serializers.ModelSerializer):
    default_role = serializers.SerializerMethodField()
    subject_count = serializers.SerializerMethodField()
    subject_sample = serializers.SerializerMethodField()

    class Meta:
        model = Team
        fields = (
            "id",
            "name",
            "workspace",
            "created_on",
            "updated_on",
            "default_role",
            "subject_count",
            "subject_sample",
        )

    @extend_schema_field(OpenApiTypes.STR)
    def get_default_role(self, instance):
        return instance.default_role_uid

    @extend_schema_field(OpenApiTypes.INT)
    def get_subject_count(self, instance) -> int:
        annotated = getattr(instance, "annotated_subject_count", None)
        if annotated is not None:
            return annotated
        return TeamSubject.objects.filter(team=instance).count()

    @extend_schema_field(TeamSubjectSampleSerializer(many=True))
    def get_subject_sample(self, instance) -> List[dict]:
        samples = list(
            TeamSubject.objects.filter(team=instance).order_by("-created_on", "-id")[
                :10
            ]
        )
        user_type = ContentType.objects.get_for_model(User)
        users = {
            u.id: u
            for u in User.objects_and_identities.filter(
                id__in=[
                    s.subject_id for s in samples if s.subject_type_id == user_type.id
                ]
            )
        }
        result = []
        for sample in samples:
            user = users.get(sample.subject_id)
            if user is None:
                continue
            result.append(
                {
                    "subject_id": user.id,
                    "subject_type": USER_SUBJECT_TYPE,
                    "subject_label": user.first_name or user.email,
                    "user_type": getattr(user, "user_type", None),
                    "team_subject_id": sample.id,
                }
            )
        return result


class TeamListSerializer(TeamSerializer):
    role_assignment_count = serializers.SerializerMethodField()

    class Meta(TeamSerializer.Meta):
        fields = (*TeamSerializer.Meta.fields, "role_assignment_count")

    @extend_schema_field(OpenApiTypes.INT)
    def get_role_assignment_count(self, instance):
        counts = self.context.get("role_assignment_counts")
        if counts is None:
            return None
        return counts.get(("Team", instance.id), 0)


class TeamsQuerySerializer(serializers.Serializer):
    search = serializers.CharField(required=False, allow_blank=True)
    sorts = serializers.CharField(required=False, allow_blank=True)


class CreateTeamSerializer(
    UnknownFieldRaisesExceptionSerializerMixin, serializers.Serializer
):
    name = serializers.CharField(max_length=160)
    default_role = serializers.CharField(required=False, allow_null=True)
    subjects = TeamSubjectInputSerializer(many=True, required=False)


class TeamSubjectSerializer(serializers.ModelSerializer):
    subject_type = serializers.SerializerMethodField()

    class Meta:
        model = TeamSubject
        fields = ("id", "subject_id", "subject_type", "team")

    @extend_schema_field(OpenApiTypes.STR)
    def get_subject_type(self, instance) -> str:
        return USER_SUBJECT_TYPE


class CreateTeamSubjectSerializer(serializers.Serializer):
    subject_type = serializers.ChoiceField(
        choices=[USER_SUBJECT_TYPE], default=USER_SUBJECT_TYPE
    )
    subject_id = serializers.IntegerField(min_value=1, required=False)
    subject_user_email = serializers.EmailField(required=False)


class TeamInvitationSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="invitation.email", read_only=True)
    invitation_id = serializers.IntegerField(read_only=True)
    team_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = WorkspaceTeamInvitation
        fields = ("id", "invitation_id", "email", "team_id", "created_on")


class CreateTeamInvitationSerializer(serializers.Serializer):
    email = serializers.EmailField()
    captcha_token = serializers.CharField(required=False, allow_blank=True)


class TeamInvitationLinkSerializer(serializers.ModelSerializer):
    team_id = serializers.IntegerField(source="scope_id", read_only=True)
    has_password = serializers.BooleanField(read_only=True)

    class Meta:
        model = WorkspaceInvitationLink
        fields = (
            "id",
            "workspace",
            "team_id",
            "name",
            "slug",
            "has_password",
            "created_on",
        )
        read_only_fields = fields


class CreateTeamInvitationLinkSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False, allow_blank=True)


class UpdateTeamInvitationLinkSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False, allow_blank=True)
    password = InvitationLinkPasswordField()

    def validate(self, attrs):
        if "name" not in attrs and "password" not in attrs:
            raise serializers.ValidationError(
                "Either the name or the password of the link must be provided."
            )
        return attrs
