"""Cross-cutting infrastructure (outermost Clean Architecture layer).

This package contains framework setup that supports all modules:
configuration, database engine, Redis client, OpenTelemetry init,
encryption helpers, exception types, and the ARQ worker bootstrap.

No domain logic lives here.
"""
