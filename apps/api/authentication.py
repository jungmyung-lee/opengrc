from rest_framework.authentication import SessionAuthentication


class SessionAuthenticationWith401(SessionAuthentication):
    """
    Session authentication with an explicit 401 response
    for unauthenticated API requests.
    """

    def authenticate_header(self, request):
        return "Session"
