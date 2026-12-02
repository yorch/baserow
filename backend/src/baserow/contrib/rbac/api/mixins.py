from baserow.throttling.handler import WorkspaceInvitationRateThrottle


class InvitationThrottleMixin:
    """
    Applies the invitation rate limit to the POST requests of a view. The throttle
    reserves a slot before the view runs; the slot is given back when the request
    fails, so only the invitations that were sent cost the user budget.
    """

    def get_throttles(self):
        throttles = super().get_throttles()
        if self.request.method == "POST":
            self.invitation_throttle = WorkspaceInvitationRateThrottle()
            throttles.append(self.invitation_throttle)
        return throttles

    def finalize_response(self, request, response, *args, **kwargs):
        if response.status_code >= 400 and hasattr(self, "invitation_throttle"):
            self.invitation_throttle.release()
        return super().finalize_response(request, response, *args, **kwargs)
