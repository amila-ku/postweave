# ADR-001: Adopt Clean Architecture for Backend

**Status:** Accepted  
**Date:** 2025-01-01  
**Deciders:** Engineering Lead  
**Review finding:** Praise — correctly applied

---

## Context

The backend is a modularised monolith built with FastAPI. We needed a structural pattern that enforces separation of concerns, makes business logic independently testable, and allows infrastructure (DB, HTTP clients, queues) to be swapped without touching domain code.

Hexagonal Architecture (Ports & Adapters) was the initial proposal but was replaced in favour of Clean Architecture, which provides more precise layer naming and an explicit rule for what data may cross each boundary.

## Decision

Adopt **Clean Architecture** (Robert C. Martin, 2012) with four named layers per module:

1. **Entities** — pure domain objects, zero external dependencies  
2. **Use Cases** — application business rules, defines abstract output ports  
3. **Interface Adapters** — controllers, presenters, repository and gateway implementations  
4. **Frameworks & Drivers** — FastAPI routers, SQLAlchemy ORM models, ARQ workers  

The **Dependency Rule** is absolute: source code dependencies point inward only. Nothing in an inner circle may reference anything in an outer circle.

Output ports (repository and service abstractions) are defined in Layer 2 and implemented in Layer 3. FastAPI `Depends()` injects concrete implementations at runtime (Dependency Inversion).

## Consequences

**Positive**
- Business logic (Layers 1–2) is testable with zero infrastructure — pure unit tests with mocked ports.
- Infrastructure can be replaced (e.g. swap PostgreSQL for a different DB) without touching use cases.
- Onboarding is predictable — every module has the same folder layout.

**Negative / trade-offs**
- More boilerplate per feature (entity, port, use case, adapter, ORM model, mapper).
- Mapping between ORM models and domain entities adds code that must be maintained.
- Requires discipline to not shortcut the layer boundaries under deadline pressure.

## Enforcement

- `import-linter` is configured to fail CI if any layer-1 or layer-2 file imports from layer-3 or layer-4.
- The canonical folder layout (`entities/`, `use_cases/`, `interface_adapters/`, `frameworks/`) is enforced by a repo structure lint script in CI.
- See `CLAUDE.md §7` for the full specification.
