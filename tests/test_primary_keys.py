"""Primary keys are UUIDv7, generated on the client.

UUIDv7 carries a millisecond timestamp in its leading bits, so keys generated one
after another land next to each other in the primary-key B-tree instead of at random
pages, as UUIDv4 keys do. The value is set by the model's `default_factory`; the
database has no server-side default for these columns.
"""

from uuid import UUID

import pytest
import sqlalchemy as sa
from sqlmodel import SQLModel

import edutap.pass_builder.models.db  # noqa: F401 -- registers the tables


def uuid_keyed_models() -> list[type[SQLModel]]:
    """Every table model of this package whose primary key is one UUID column."""
    models = []
    for mapper in SQLModel._sa_registry.mappers:
        cls = mapper.class_
        if not cls.__module__.startswith("edutap.pass_builder."):
            continue
        key = mapper.local_table.primary_key.columns
        if len(key) == 1 and isinstance(next(iter(key)).type, sa.Uuid):
            models.append(cls)
    return sorted(models, key=lambda cls: cls.__name__)


def test_the_package_has_uuid_keyed_tables():
    # Guards the parametrisation below: an empty list would pass every test.
    assert len(uuid_keyed_models()) == 11


@pytest.mark.parametrize("model", uuid_keyed_models(), ids=lambda cls: cls.__name__)
def test_a_new_row_gets_a_uuid7_primary_key(model):
    key_name = next(iter(model.__table__.primary_key.columns)).name
    first = getattr(model(), key_name)
    second = getattr(model(), key_name)

    assert isinstance(first, UUID)
    assert first.version == 7
    assert first != second
