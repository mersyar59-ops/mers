# FILE: modules/jobs/exceptions.py

class JobError(Exception):
    """Base exception for jobs"""
    pass


class PanelConnectionError(JobError):
    """Panel connection failed"""
    pass


class InsufficientFundsError(JobError):
    """User has insufficient funds"""
    pass


class RenewalError(JobError):
    """Renewal failed"""
    pass


class UserNotFoundError(JobError):
    """User not found in panel"""
    pass


class ConfigurationError(JobError):
    """Configuration error"""
    pass
