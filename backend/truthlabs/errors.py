class CheckError(Exception):
    """A check stopped. The message is shown to the user."""


class ServiceError(CheckError):
    """The failure was on our side, so the check is given back to the user's allowance."""
