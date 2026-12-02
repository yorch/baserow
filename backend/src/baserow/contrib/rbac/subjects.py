from typing import List

from django.contrib.auth.models import AbstractUser
from django.db.models import (
    CharField,
    Count,
    F,
    QuerySet,
    Value,
)
from django.db.models.functions import Cast

from rest_framework import serializers

from baserow.core.models import Workspace
from baserow.core.registries import SubjectType
from baserow.core.types import Subject

from .constants import TEAM_SUBJECT_TYPE
from .models import Team, TeamSubject
from .operations import ListTeamsOperationType


class TeamSubjectSerializer(serializers.ModelSerializer):
    subject_count = serializers.IntegerField(read_only=True, required=False)

    class Meta:
        model = Team
        fields = ("id", "name", "subject_count")


class TeamSubjectType(SubjectType):
    """A team is a subject: it can be given roles, which its members get."""

    type = TEAM_SUBJECT_TYPE
    model_class = Team
    display_name_field = "name"
    options_list_operation_type = ListTeamsOperationType.type

    def get_type_display_name(self):
        return "Team"

    def get_display_name(self, subject: Team) -> str:
        return subject.name

    def get_queryset(self, include_trash: bool = False) -> QuerySet[Team]:
        return Team.objects_and_trash.all() if include_trash else Team.objects.all()

    def get_trashed_subjects_queryset(self) -> QuerySet[Team]:
        return Team.trash.all()

    def get_options_queryset(
        self,
        workspace: Workspace | None = None,
        search: str = "",
        exclude_ids: List[int] | None = None,
    ):
        queryset = Team.objects.exclude(id__in=exclude_ids or [])
        if workspace is not None:
            queryset = queryset.filter(workspace=workspace)
        if search:
            queryset = queryset.filter(name__icontains=search)
        return queryset.annotate(
            subject_id=F("id"),
            subject_type=Value(self.type, output_field=CharField()),
            subject_name=F("name"),
            subject_label=F("name"),
            subject_email=Cast(Value(None), output_field=CharField()),
            subject_count=Count("subjects"),
            subject_user_type=Cast(Value(None), output_field=CharField()),
        ).values(
            "subject_id",
            "subject_type",
            "subject_name",
            "subject_label",
            "subject_email",
            "subject_count",
            "subject_user_type",
        )

    def are_in_workspace(
        self,
        subjects: List[Subject],
        workspace: Workspace,
        include_trash: bool = False,
    ) -> List[bool]:
        manager = Team.objects_and_trash if include_trash else Team.objects
        ids = set(
            manager.filter(
                workspace=workspace, id__in=[s.id for s in subjects]
            ).values_list("id", flat=True)
        )
        return [subject.id in ids for subject in subjects]

    def get_serializer(self, model_instance, **kwargs):
        return TeamSubjectSerializer(model_instance, **kwargs)

    def get_users_included_in_subject(self, subject: Team) -> List[AbstractUser]:
        from baserow.core.models import User

        user_ids = TeamSubject.objects_and_trash.filter(team=subject).values_list(
            "subject_id", flat=True
        )
        return list(User.objects_and_identities.filter(id__in=user_ids))
