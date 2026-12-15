"""
API v1 RoleUserAssignment dataclass and transform mixin.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Union

from ....platform.base_transform import BaseTransformMixin
from ....platform.types import EndpointOperation, TransformContext
from ....resource_type_map import ASSIGNMENT_TYPE_PATH_MAP, get_expected_assignment_type, service_kind


def _resolve_fk(manager, endpoint: str, lookup_field: str, value, numeric_is_id: bool = True) -> Optional[int]:
    """Resolve a name or id to an integer ID, failing if a supplied name is missing."""
    if value is None:
        return None
    if numeric_is_id and str(value).isdigit():
        return int(value)
    if manager is None:
        raise ValueError("Cannot resolve %s %r to an ID without an API client" % (lookup_field, value))
    result = manager.lookup_resource_id(endpoint, lookup_field, str(value), numeric_is_id=numeric_is_id)
    if result is None:
        raise ValueError("Resource '%s' %s=%s not found" % (endpoint, lookup_field, value))
    return result


def _is_resource_not_found(exc: ValueError) -> bool:
    """Return whether an FK lookup failed only because that resource was absent."""
    message = str(exc)
    return message.startswith("Resource '") and message.endswith(" not found")


def _role_content_type(manager, role_definition_id):
    """Read the role content type for safe object-name resolution."""
    if manager is None or role_definition_id is None:
        return None
    try:
        role = manager.search_api(f"/api/gateway/v1/role_definitions/{role_definition_id}/", service="gateway")
    except Exception:
        return None
    content_type = role.get("content_type")
    if isinstance(content_type, dict):
        content_type = content_type.get("model") or content_type.get("name")
    return content_type if isinstance(content_type, str) else None


def _endpoint_for_assignment_type(assignment_type):
    if assignment_type in ("organizations", "teams"):
        return assignment_type, "gateway"
    path = ASSIGNMENT_TYPE_PATH_MAP.get(assignment_type, "")
    endpoint = path.rstrip("/").rsplit("/", 1)[-1] if path else None
    return endpoint, service_kind(assignment_type) if endpoint else None


@dataclass
class APIRoleUserAssignment_v1(BaseTransformMixin):
    """API v1 representation of a role-user assignment."""

    role_definition: Optional[int] = None
    user: Optional[int] = None
    user_ansible_id: Optional[str] = None
    object_id: Optional[int] = None
    object_ansible_id: Optional[str] = None

    # Read-only
    id: Optional[int] = None
    url: Optional[str] = None
    created: Optional[str] = None
    modified: Optional[str] = None


class RoleUserAssignmentTransformMixin_v1(BaseTransformMixin):
    """Transform mixin for RoleUserAssignment API v1."""

    @classmethod
    def from_ansible_data(
        cls,
        ansible_instance,
        context: Union[TransformContext, Dict[str, Any]],
    ) -> APIRoleUserAssignment_v1:
        api_data: Dict[str, Any] = {}
        manager = context.manager if isinstance(context, TransformContext) else context.get("manager")

        # Resolve role_definition name -> id
        role_definition = getattr(ansible_instance, "role_definition", None)
        role_definition_id = None
        if role_definition is not None:
            resolved = _resolve_fk(manager, "role_definitions", "name", role_definition)
            if resolved is not None:
                role_definition_id = resolved
                api_data["role_definition"] = resolved

        object_name = getattr(ansible_instance, "object_name", None)
        object_id_input = getattr(ansible_instance, "object_id", None)
        needs_type_resolution = bool(object_name) or (object_id_input is not None and not str(object_id_input).isdigit())
        role_content_type = _role_content_type(manager, role_definition_id) if needs_type_resolution else None
        expected_assignment_type = get_expected_assignment_type(role_content_type) if role_content_type else None

        # Pass an already-resolved user ID directly; otherwise resolve the username.
        user_id = getattr(ansible_instance, "user_id", None)
        if user_id is not None:
            api_data["user"] = user_id
        else:
            user = getattr(ansible_instance, "user", None)
            if user is not None:
                resolved = _resolve_fk(manager, "users", "username", user, numeric_is_id=not isinstance(user, str))
                if resolved is not None:
                    api_data["user"] = resolved

        user_ansible_id = getattr(ansible_instance, "user_ansible_id", None)
        if user_ansible_id is not None:
            api_data["user_ansible_id"] = user_ansible_id

        object_type = getattr(ansible_instance, "object_type", None)
        if object_name and object_type:
            if expected_assignment_type and object_type != expected_assignment_type:
                raise ValueError(
                    "object_type %r does not match role definition content type %r (expected %r)"
                    % (object_type, role_content_type, expected_assignment_type)
                )
            from .role_team_assignment import _resolve_named_object_id

            api_data["object_id"] = _resolve_named_object_id(
                manager,
                {
                    "name": object_name,
                    "type": object_type,
                    "organization": getattr(ansible_instance, "organization", None),
                    "credential_type": getattr(ansible_instance, "object_credential_type", None),
                },
            )

        object_id = getattr(ansible_instance, "object_id", None)
        if object_id is not None:
            # Ensure object_id is always an integer for the API.
            if isinstance(object_id, int):
                api_data["object_id"] = object_id
            elif str(object_id).isdigit():
                api_data["object_id"] = int(object_id)
            elif manager:
                # object_id is a name string — derive entity type from role_definition to
                # make a targeted lookup rather than trying all common types blindly.
                role_def_name = getattr(ansible_instance, "role_definition", "") or ""
                if expected_assignment_type:
                    expected_endpoint, expected_service = _endpoint_for_assignment_type(expected_assignment_type)
                    _entity_candidates = [(expected_endpoint, expected_service)] if expected_endpoint else []
                elif role_def_name.lower().startswith("organization"):
                    _entity_candidates = [("organizations", "gateway"), ("teams", "gateway")]
                elif role_def_name.lower().startswith("team"):
                    _entity_candidates = [("teams", "gateway"), ("organizations", "gateway")]
                else:
                    _entity_candidates = [("organizations", "gateway"), ("teams", "gateway")]

                resolved = None
                for endpoint in _entity_candidates:
                    try:
                        resolved = _resolve_fk(manager, endpoint, "name", object_id)
                    except ValueError as exc:
                        if _is_resource_not_found(exc):
                            continue
                        raise
                    if resolved is not None:
                        api_data["object_id"] = resolved
                        break

                if resolved is None:
                    # All lookups failed — cannot send a name string as object_id to the API.
                    raise ValueError(
                        "Cannot resolve object name '%s' to an integer ID. "
                        "Checked endpoints: %s. "
                        "Ensure the resource exists or pass an integer object_id directly."
                        % (object_id, ", ".join(endpoint for endpoint, service_name in _entity_candidates))
                    )
            else:
                # No manager available — we have no way to resolve the name.
                raise ValueError("object_id '%s' is not an integer and no manager is available to resolve it. Please provide an integer object_id." % object_id)

        object_ansible_id = getattr(ansible_instance, "object_ansible_id", None)
        if object_ansible_id is not None:
            api_data["object_ansible_id"] = object_ansible_id

        for ro in ("id", "url", "created", "modified"):
            val = getattr(ansible_instance, ro, None)
            if val is not None:
                api_data[ro] = val

        return APIRoleUserAssignment_v1(**api_data)

    @classmethod
    def get_endpoint_operations(cls) -> Dict[str, EndpointOperation]:
        return {
            "create": EndpointOperation(
                path="/api/gateway/v1/role_user_assignments/",
                method="POST",
                fields=["role_definition", "user", "user_ansible_id", "object_id", "object_ansible_id"],
                required_for="create",
                order=1,
            ),
            "delete": EndpointOperation(
                path="/api/gateway/v1/role_user_assignments/{id}/",
                method="DELETE",
                fields=[],
                path_params=["id"],
                required_for="delete",
                order=1,
            ),
            "get": EndpointOperation(
                path="/api/gateway/v1/role_user_assignments/{id}/",
                method="GET",
                fields=[],
                path_params=["id"],
                required_for="find",
                order=1,
            ),
            "list": EndpointOperation(
                path="/api/gateway/v1/role_user_assignments/",
                method="GET",
                fields=[],
                required_for="find",
                order=1,
            ),
        }

    @classmethod
    def get_lookup_field(cls) -> str:
        return "id"

    @classmethod
    def get_find_list_query_params(cls, ansible_data) -> Dict[str, Any]:
        """Build query params for finding an existing assignment."""
        params = {}
        role_def = getattr(ansible_data, "role_definition", None)
        if role_def is not None:
            params["role_definition"] = role_def
        user_id = getattr(ansible_data, "user_id", None)
        if user_id is not None:
            params["user"] = user_id
        else:
            user = getattr(ansible_data, "user", None)
            if user is not None:
                params["user"] = user
        user_ansible_id = getattr(ansible_data, "user_ansible_id", None)
        if user_ansible_id is not None:
            params["user_ansible_id"] = user_ansible_id
        object_id = getattr(ansible_data, "object_id", None)
        if object_id is not None:
            params["object_id"] = object_id
        object_ansible_id = getattr(ansible_data, "object_ansible_id", None)
        if object_ansible_id is not None:
            params["object_ansible_id"] = object_ansible_id
        return params

    @classmethod
    def from_api(
        cls,
        api_data: Dict[str, Any],
        context: Union[TransformContext, Dict[str, Any]],
    ):
        from ....ansible_models.role_user_assignment import AnsibleRoleUserAssignment

        return AnsibleRoleUserAssignment(
            role_definition=str(api_data.get("role_definition", "")),
            user_id=api_data.get("user"),
            user_ansible_id=api_data.get("user_ansible_id"),
            object_id=api_data.get("object_id"),
            object_ansible_id=api_data.get("object_ansible_id"),
            id=api_data.get("id"),
            url=api_data.get("url"),
            created=api_data.get("created"),
            modified=api_data.get("modified"),
        )
