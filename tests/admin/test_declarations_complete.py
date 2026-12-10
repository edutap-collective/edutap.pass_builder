"""Every management route names its admin permission.

Checked on the route objects, not the source: a new route without a
declaration must turn this red, because in the admin mount an undeclared
route would be reachable with authentication alone.
"""

from typing import Annotated, get_args

from fastapi import Depends
from fastapi.params import Depends as DependsMarker
from fastapi.routing import APIRoute

from edutap.pass_builder.admin.permissions import declares
from edutap.pass_builder.routers import audit, credentials, fields, templates
from edutap.pass_builder.ui.routers import tenants


def permission_of(entry: object) -> str | None:
    """Return the permission one entry of `route.dependencies` declares, if any.

    Since fastapi 0.167 an entry is either `Depends(...)` or
    `Annotated[..., Depends(...)]`; only the first has `.dependency`, so the
    marker is looked up in the Annotated metadata for the second.
    """
    if isinstance(entry, DependsMarker):
        markers = [entry]
    else:
        markers = [
            item for item in get_args(entry)[1:] if isinstance(item, DependsMarker)
        ]
    for marker in markers:
        call = marker.dependency
        if getattr(call, "__qualname__", "").startswith("declares."):
            return getattr(call, "__declared_permission__")  # noqa: B009
    return None


def declared_permissions(route: APIRoute) -> list[str]:
    found = []
    for entry in route.dependencies:
        permission = permission_of(entry)
        if permission is not None:
            found.append(permission)
    return found


def routes_of(router) -> list[APIRoute]:
    return [r for r in router.routes if isinstance(r, APIRoute)]


def test_every_management_route_declares_exactly_one_permission():
    undeclared = []
    for router in (templates.router, credentials.router, fields.router, audit.router):
        for route in routes_of(router):
            if len(declared_permissions(route)) != 1:
                undeclared.append(f"{sorted(route.methods or ())} {route.path}")
    assert undeclared == []


def test_the_ui_client_routes_declare_client_permissions():
    by_route = {
        f"{sorted(r.methods or ())[0]} {r.path}": declared_permissions(r)
        for r in routes_of(tenants.router)
    }
    assert by_route["GET /tenants/{tenant_id}/clients"] == ["clients:read"]
    assert by_route["POST /tenants/{tenant_id}/clients"] == ["clients:write"]
    assert by_route["POST /tenants/{tenant_id}/clients/{client_id}/revoke"] == [
        "clients:write"
    ]
    # The tenant list has no tenant segment to check against; it stays behind
    # authentication alone, which is what the admin-ui design record asks for
    # ("the interface therefore shows tenants").
    assert by_route["GET /tenants"] == []


def test_reads_and_writes_are_told_apart():
    by_route = {
        f"{sorted(r.methods or ())[0]} {r.path}": declared_permissions(r)
        for r in routes_of(templates.router)
    }
    assert by_route["GET /templates"] == ["templates:read"]
    assert by_route["POST /templates"] == ["templates:write"]


def test_fields_refresh_is_its_own_verb():
    by_route = {
        f"{sorted(r.methods or ())[0]} {r.path}": declared_permissions(r)
        for r in routes_of(fields.router)
    }
    assert by_route["POST /fields/refresh"] == ["fields:refresh"]
    assert by_route["GET /fields"] == ["fields:read"]


def test_a_permission_declared_in_either_dependency_form_is_found():
    # fastapi 0.167 accepts `Annotated[..., Depends(...)]` in `dependencies`
    # besides `Depends(...)`. A declaration written the new way must count,
    # or the completeness check above would call that route undeclared.
    plain = Depends(declares("templates:read"))
    annotated = Annotated[None, Depends(declares("templates:write"))]
    assert permission_of(plain) == "templates:read"
    assert permission_of(annotated) == "templates:write"


def test_a_dependency_that_declares_nothing_yields_no_permission():
    async def unrelated() -> None:
        return None

    assert permission_of(Depends(unrelated)) is None
    assert permission_of(Annotated[None, Depends(unrelated)]) is None
