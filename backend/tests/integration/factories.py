"""factory_boy factories for integration tests (CLAUDE.md §10.2).

They *build* ORM rows (``Factory.build``) rather than saving them: factory_boy
has no async SQLAlchemy session support, so tests add the built rows to their
own :func:`core.db.session_scope`. Use :func:`add_workspace_graph` for the
user → workspace → channel chain most tests hang posts on.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import factory
from sqlalchemy.ext.asyncio import AsyncSession

from modules.auth.frameworks.orm_models import UserORM
from modules.channels.shared.frameworks.orm_models import ChannelORM
from modules.media.frameworks.orm_models import MediaAssetORM
from modules.posts.frameworks.orm_models import PostChannelORM, PostMediaORM, PostORM
from modules.workspaces.frameworks.orm_models import WorkspaceORM


class UserFactory(factory.Factory):
    """A user with a unique, non-routable email."""

    class Meta:
        model = UserORM

    id = factory.LazyFunction(uuid4)
    email = factory.LazyAttribute(lambda o: f"{o.id}@example.invalid")
    password_hash = "x"


class WorkspaceFactory(factory.Factory):
    """A workspace; pass ``owner_id``."""

    class Meta:
        model = WorkspaceORM

    id = factory.LazyFunction(uuid4)
    name = "Integration test"
    slug = factory.LazyAttribute(lambda o: f"it-{o.id.hex[:12]}")


class ChannelFactory(factory.Factory):
    """A direct Twitter channel; pass ``workspace_id``."""

    class Meta:
        model = ChannelORM

    id = factory.LazyFunction(uuid4)
    platform = "twitter"
    external_account_id = factory.LazyAttribute(lambda o: f"ext-{o.id.hex[:8]}")
    encrypted_access_token = "not-a-real-token"


class MediaAssetFactory(factory.Factory):
    """A READY image; pass ``workspace_id`` and ``uploaded_by``."""

    class Meta:
        model = MediaAssetORM

    id = factory.LazyFunction(uuid4)
    r2_key = factory.LazyAttribute(lambda o: f"test/{o.id}.jpg")
    cdn_url = factory.LazyAttribute(lambda o: f"https://cdn.example.invalid/{o.r2_key}")
    mime_type = "image/jpeg"
    file_size_bytes = 1024
    status = "READY"


class PostFactory(factory.Factory):
    """A SCHEDULED post due now; pass ``workspace_id`` and ``created_by``."""

    class Meta:
        model = PostORM

    id = factory.LazyFunction(uuid4)
    content = factory.LazyFunction(lambda: {"twitter": {"text": "hello"}})
    status = "SCHEDULED"
    scheduled_at_utc = factory.LazyFunction(lambda: datetime.now(UTC))
    user_timezone = "UTC"


class PostChannelFactory(factory.Factory):
    """A PENDING fan-out row; pass ``post_id``, ``channel_id``, ``scheduled_at_utc``."""

    class Meta:
        model = PostChannelORM

    id = factory.LazyFunction(uuid4)
    status = "PENDING"


class PostMediaFactory(factory.Factory):
    """Links a post to a media asset; pass ``post_id`` and ``media_id``."""

    class Meta:
        model = PostMediaORM

    position = 0


async def add_workspace_graph(session: AsyncSession) -> tuple[UserORM, WorkspaceORM, ChannelORM]:
    """Add a user, a workspace they own and one channel; flush; return them."""
    user = UserFactory.build()
    session.add(user)
    await session.flush()
    workspace = WorkspaceFactory.build(owner_id=user.id)
    session.add(workspace)
    await session.flush()
    channel = ChannelFactory.build(workspace_id=workspace.id)
    session.add(channel)
    await session.flush()
    return user, workspace, channel
