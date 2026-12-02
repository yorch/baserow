import json
from functools import cache
from pathlib import Path

from baserow.core.utils import get_embedded_share_url

from .constants import (
    DEFAULT_WIDGET_COLOR,
    DEFAULT_WIDGET_TEXT_COLOR,
    PUBLIC_CHAT_PATH,
)
from .models import WebsiteWidgetAgentChannel

# The contrast ratio at which black text reads better than white text.
LUMINANCE_THRESHOLD = 0.179
CONFIG_PLACEHOLDER = "__WIDGET_CONFIG__"


def get_chat_url(slug: str, embedded: bool = True) -> str:
    """
    :param slug: The secret in the address of a public chat.
    :param embedded: Whether the page is shown inside a website's frame.
    :return: The address of the chat page.
    """

    url = get_embedded_share_url(f"{PUBLIC_CHAT_PATH}/{slug}")
    return f"{url}?embedded=true" if embedded else url


def readable_text_color(background: str) -> str:
    """
    :param background: The `#rrggbb` color of the button.
    :return: Black or white, whichever reads better on it.
    """

    try:
        channels = [int(background[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    except ValueError:
        return DEFAULT_WIDGET_TEXT_COLOR
    linear = [
        value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    luminance = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    return "#000000" if luminance > LUMINANCE_THRESHOLD else "#ffffff"


@cache
def _read_template() -> str:
    return (Path(__file__).parent / "assets" / "website_widget.js").read_text(
        encoding="utf-8"
    )


def build_widget_script(widget: WebsiteWidgetAgentChannel) -> str:
    """
    :param widget: The widget a website embeds.
    :return: The script that adds its button and panel to the page.
    """

    color = widget.accent_color or DEFAULT_WIDGET_COLOR
    config = {
        "id": f"baserow-agent-widget-{widget.slug}",
        "chatUrl": get_chat_url(widget.slug),
        "color": color,
        "textColor": readable_text_color(color)
        if widget.accent_color
        else DEFAULT_WIDGET_TEXT_COLOR,
        "position": widget.button_position,
        "text": widget.button_text,
        "title": widget.title or widget.agent.name,
    }
    # The config sits inside a script, which `</script>` would end early.
    serialized = json.dumps(config).replace("</", "<\\/")
    return _read_template().replace(CONFIG_PLACEHOLDER, serialized)
