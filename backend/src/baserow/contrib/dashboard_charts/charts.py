from django.db import models


class ChartSeriesChartType(models.TextChoices):
    """How a series of a chart widget is drawn."""

    BAR = "Bar", "Bar"
    LINE = "Line", "Line"


class PieChartSeriesChartType(models.TextChoices):
    """How a series of a pie chart widget is drawn."""

    PIE = "Pie", "Pie"
    DOUGHNUT = "Doughnut", "Doughnut"
