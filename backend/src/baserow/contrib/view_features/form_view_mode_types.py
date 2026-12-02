from baserow.contrib.database.views.registries import FormViewModeType


class FormViewModeTypeSurvey(FormViewModeType):
    """
    A form that shows one question at a time. The mode only changes the
    presentation, the submission API is identical to the regular form mode.
    """

    type = "survey"
