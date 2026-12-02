from django.conf import settings

from rest_framework.throttling import AnonRateThrottle

from baserow.core.utils import get_user_remote_ip_address_from_request


class _PublicChatAnonThrottle(AnonRateThrottle):
    """
    Limits what one anonymous visitor can do on one public chat. Visitors are told
    apart by their IP address, and a chat by its slug, so a busy chat doesn't slow
    the others down. The rate comes from a setting; when empty there is no limit.
    """

    rate_setting_name: str

    def get_rate(self):
        return getattr(settings, self.rate_setting_name, None) or None

    def get_cache_key(self, request, view):
        # Requests of signed in Baserow users aren't anonymous visitors.
        if request.user and request.user.is_authenticated:
            return None
        slug = view.kwargs.get("slug", "")
        return self.cache_format % {
            "scope": self.scope,
            "ident": f"{get_user_remote_ip_address_from_request(request)}:{slug}",
        }


class PublicChatAuthRateThrottle(_PublicChatAnonThrottle):
    """Guards the password check of a public chat against guessing."""

    scope = "agent_public_chat_auth"
    rate_setting_name = "BASEROW_AGENT_PUBLIC_CHAT_AUTH_THROTTLE_RATE"


class PublicChatStartRateThrottle(_PublicChatAnonThrottle):
    """Limits how many conversations a visitor can start, each one runs the agent."""

    scope = "agent_public_chat_start"
    rate_setting_name = "BASEROW_AGENT_PUBLIC_CHAT_START_THROTTLE_RATE"
