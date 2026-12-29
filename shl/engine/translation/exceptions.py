"""
File: exceptions.py — module for Translation exceptions for SHL.
Author: Tuomas Lähteenmäki
Version: 0.2.0
License: MIT
Description: Explicit error taxonomy for isolating, capturing, and managing
             upstream client network errors, quotas, and structural anomalies.
"""


class TranslationError(Exception):
    """The translation failed. All the other exceptions are its subclasses."""


class UnchangedTranslationError(TranslationError):
    """Raised when a provider returns the original text."""


class NoTranslationError(TranslationError):
    """Raised when a provider answers that it has no translation for the text."""


class ServiceUnavailableError(TranslationError):
    """The services did not answer or did not translate the text."""


class NoServiceAnsweredError(ServiceUnavailableError):
    """No service can be used now, so other texts would fail as well."""


class NoServiceEnabledError(NoServiceAnsweredError):
    """No service is on in the policy, or those that are on have no key."""


class RateLimitExceededError(TranslationError):
    """The quota of a service, or its limit in SHL, is used up."""


class LanguageNotSupportedError(TranslationError):
    """No enabled service supports the language pair."""


class ProviderAccessError(TranslationError):
    """The key is missing or wrong."""


class InvalidRequestError(TranslationError):
    """The request is not valid."""


class TextTooLongError(RateLimitExceededError, InvalidRequestError):
    """The text is longer than a service takes at once."""
