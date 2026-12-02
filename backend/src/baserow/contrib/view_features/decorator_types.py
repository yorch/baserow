from baserow.contrib.database.views.registries import DecoratorType


class LeftBorderColorDecoratorType(DecoratorType):
    """Colors the left border of a row."""

    type = "left_border_color"


class BackgroundColorDecoratorType(DecoratorType):
    """Colors the background of a row."""

    type = "background_color"
