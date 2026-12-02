from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from baserow.core.storage import get_default_storage
from baserow.core.user_files.handler import UserFileHandler

if TYPE_CHECKING:
    from pydantic_ai.messages import UserContent


@dataclass
class AIFile:
    """
    A user file that is being prepared to be sent to a generative AI provider.

    The file handlers of the generative AI model types set `content` (the
    representation sent in the prompt) and `provider_file_id` (when the file was
    uploaded to the provider and must be deleted afterwards).
    """

    name: str
    original_name: str
    size: int
    mime_type: str
    content: Optional["UserContent"] = None
    provider_file_id: Optional[str] = None

    @property
    def file_path(self) -> str:
        return UserFileHandler().user_file_path(self.name)

    def read_content(self) -> bytes:
        """
        :return: The bytes of the stored file.
        """

        storage = get_default_storage()
        with storage.open(self.file_path, "rb") as file:
            return file.read()
