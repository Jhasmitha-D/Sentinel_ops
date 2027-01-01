"""Errors a service raises. main.py turns each into {"detail": text} with its status code."""


class ServiceError(Exception):
    status_code = 400


class Invalid(ServiceError):
    status_code = 400


class NotSignedIn(ServiceError):
    status_code = 401


class Forbidden(ServiceError):
    status_code = 403


class NotFound(ServiceError):
    status_code = 404


class Conflict(ServiceError):
    status_code = 409
