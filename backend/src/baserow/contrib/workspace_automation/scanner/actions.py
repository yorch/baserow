import dataclasses
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from baserow.core.action.registries import (
    ActionScopeStr,
    ActionType,
    ActionTypeDescription,
)
from baserow.core.action.scopes import RootActionScopeType

from ..models import DataScan
from .handler import DataScanHandler


@dataclasses.dataclass
class DataScanActionParams:
    scan_id: int
    scan_name: str


class _DataScanActionType(ActionType):
    """
    The actions of the data scans are only recorded for the action history, they
    can't be undone.
    """

    Params = DataScanActionParams

    @classmethod
    def scope(cls) -> ActionScopeStr:
        return RootActionScopeType.value()

    @classmethod
    def _register(cls, user: AbstractUser, scan: DataScan):
        cls.register_action(
            user, cls.Params(scan_id=scan.id, scan_name=scan.name), cls.scope()
        )


class CreateDataScanActionType(_DataScanActionType):
    type = "create_data_scan"
    description = ActionTypeDescription(
        _("Create data scan"),
        _('Data scan "%(scan_name)s" (%(scan_id)s) created'),
    )

    @classmethod
    def do(cls, user: AbstractUser, **values: Any) -> DataScan:
        scan = DataScanHandler().create_scan(user, **values)
        cls._register(user, scan)
        return scan


class UpdateDataScanActionType(_DataScanActionType):
    type = "update_data_scan"
    description = ActionTypeDescription(
        _("Update data scan"),
        _('Data scan "%(scan_name)s" (%(scan_id)s) updated'),
    )

    @classmethod
    def do(cls, user: AbstractUser, scan: DataScan, **values: Any) -> DataScan:
        scan = DataScanHandler().update_scan(scan, **values)
        cls._register(user, scan)
        return scan


class DeleteDataScanActionType(_DataScanActionType):
    type = "delete_data_scan"
    description = ActionTypeDescription(
        _("Delete data scan"),
        _('Data scan "%(scan_name)s" (%(scan_id)s) deleted'),
    )

    @classmethod
    def do(cls, user: AbstractUser, scan: DataScan) -> None:
        scan_id, scan_name = scan.id, scan.name
        DataScanHandler().delete_scan(scan)
        cls.register_action(
            user, cls.Params(scan_id=scan_id, scan_name=scan_name), cls.scope()
        )
