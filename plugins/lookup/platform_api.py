# (c) 2020 Ansible Project
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = """
name: platform_api
author: John Westcott IV (@john-westcott-iv)
short_description: Search the API for objects
requirements:
  - None
description:
  - Query Ansible Automation Platform component API endpoints via the Platform Gateway.
  - Supports pagination (C(return_all)), filtering (C(query_params)), and returning full objects (C(return_objects)) or IDs (C(return_ids)).
  - Use for read-only lookups of users, teams, organizations, settings, and other resources managed by C(ansible.platform) modules.
  - Relative endpoints use the explicit O(service), then the registered service for the resource, then Gateway.
  - Controller resources with registered defaults are C(instances), C(instance_groups), C(job_templates), and C(workflow_job_templates).
  - Event-Driven Ansible resources with registered defaults are C(activations) and C(decision-environments).
  - Shared resources such as C(users) and C(organizations) default to Gateway. Use O(service) to select a different API.
  - Full API paths such as C(/api/eda/v1/organizations/) take precedence over O(service) and registered defaults.
  - The Automation Controller, Platform Gateway, Event-Driven Ansible, and Galaxy APIs can all be queried through the gateway.
options:
  _terms:
    description:
      - The API endpoint to query.
      - A relative endpoint such as C(users) or C(instances/42) or a full API path with or without the leading slash.
    required: True
  service:
    description:
      - API service to use for a relative endpoint. Supported identifiers include V(gateway), V(controller), and V(eda).
      - Overrides the registered resource service. The client selects the API version for the service.
    type: str
  aap_hostname:
    description:
      - Alias for O(host), accepted for consistency with ansible.platform modules.
    type: str
  aap_username:
    description:
      - Alias for O(username).
    type: str
  aap_password:
    description:
      - Alias for O(password).
    type: str
  aap_token:
    description:
      - Alias for O(oauth_token).
    type: raw
  aap_validate_certs:
    description:
      - Alias for O(verify_ssl).
    type: bool
  aap_request_timeout:
    description:
      - Alias for O(request_timeout).
    type: float
  query_params:
    description:
      - The query parameters to search for in the form of key/value pairs.
    type: dict
    required: False
    aliases: [query, data, filter, params]
  expect_objects:
    description:
      - Error if the response does not contain either a detail view or a list view.
    type: boolean
    default: False
    aliases: [expect_object]
  expect_one:
    description:
      - Error if the response contains more than one object.
    type: boolean
    default: False
  return_objects:
    description:
      - If a list view is returned, promote the list of results to the top-level of list returned.
      - Allows using this lookup plugin to loop over objects without additional work.
    type: boolean
    default: True
  return_all:
    description:
      - If the response is paginated, return all pages.
    type: boolean
    default: False
  return_ids:
    description:
      - If response contains objects, promote the id key to the top-level entries in the list.
      - Allows looking up a related object and passing it as a parameter to another module.
      - This will convert the return to a string or list of strings depending on the number of selected items.
    type: boolean
    aliases: [return_id]
    default: False
  max_objects:
    description:
      - if C(return_all) is true, this is the maximum of number of objects to return from the list.
      - If a list view returns more an max_objects an exception will be raised
    type: integer
    default: 1000
extends_documentation_fragment: ansible.platform.auth_lookup
notes:
  - If the query is not filtered properly this can cause a performance impact.
"""

RETURN = """
_raw:
  description:
    - Response from the API
  type: dict
  returned: on successful request
"""

EXAMPLES = """
- name: Load notification settings
  set_fact:
    notification_settings: "{{ lookup('ansible.platform.platform_api', 'settings/notification') }}"

- name: Load the notification settings specifying the connection info
  set_fact:
    notification_settings: "{{ lookup('ansible.platform.platform_api', 'settings/notification', host='gateway.example.com',
                             username='admin', password=my_pass_var, verify_ssl=False) }}"

- name: Report the usernames of all users with admin privs
  debug:
    msg: "Admin users: {{ admins }}"
  vars:
    admins: "{{ query('ansible.platform.platform_api', 'users', query_params={ 'is_superuser': true }) | map(attribute='username') | join(', ') }}"

- name: debug all organizations in a loop  # use query to return a list
  debug:
    msg: "Organization description={{ item['description'] }} id={{ item['id'] }}"
  loop: "{{ query('ansible.platform.platform_api', 'organizations') }}"
  loop_control:
    label: "{{ item['name'] }}"

- name: Make sure user 'john' is an org admin of the default org if the user exists
  role:
    organization: Default
    role: admin
    user: john
  when: "lookup('ansible.platform.platform_api', 'users', query_params={ 'username': 'john' }) | length == 1"

- name: Create an inventory group with all 'foo' hosts
  group:
    name: "Foo Group"
    inventory: "Demo Inventory"
    hosts: >-
      {{ query(
           'ansible.platform.platform_api',
            'hosts', service='controller',
            query_params={ 'name__startswith' : 'foo', },
        ) | map(attribute='name') | list }}
  register: group_creation

- name: List Controller instances using the registered service
  set_fact:
    controller_instances: "{{ query('ansible.platform.platform_api', 'instances') }}"

- name: List Controller instances with up to two retries
  set_fact:
    controller_instances: "{{ query('ansible.platform.platform_api', 'instances', max_retries=2, retry_backoff_factor=3) }}"

- name: List organizations in EDA via the gateway
  set_fact:
    eda_organizations: "{{ lookup('ansible.platform.platform_api', 'api/eda/v1/organizations', host='gateway.example.com',
                             username='admin', password=my_pass_var, verify_ssl=False) }}"
...
"""

from ansible.errors import AnsibleError  # noqa
from ansible.module_utils._text import to_native  # noqa
from ansible.plugins.lookup import LookupBase  # noqa
from ansible.utils.display import Display  # noqa


_SUPPORTED_SERVICES = frozenset(("gateway", "controller", "eda", "galaxy"))

_RESOURCE_SERVICES = {
    "activations": "eda",
    "decision-environments": "eda",
    "instance_groups": "controller",
    "instances": "controller",
    "job_templates": "controller",
    "workflow_job_templates": "controller",
}


class LookupModule(LookupBase):
    """
    Lookup plugin that queries component APIs through the Platform Gateway.

    All HTTP/SSL work is delegated to the manager subprocess via
    spawn_ephemeral_client() + client.search_api(), keeping the forked Ansible
    worker process completely free of SSL initialisation.  This avoids the
    macOS + Python 3.12 SIGABRT ("A worker was found in a dead state") that
    occurs when urllib or requests initialises an SSL context inside a fork.

    The stable-2.6 call signature is fully preserved: the same plugin options
    (host, username, password, verify_ssl, oauth_token, request_timeout,
    query_params, return_objects, return_ids, expect_one, expect_objects,
    return_all, max_objects) are accepted unchanged.  aap_module.py and
    aap_object.py are retained in plugins/module_utils/ for import backward
    compatibility with any custom code that imports them directly.
    """

    display = Display()

    @staticmethod
    def _to_plain(value):
        """Convert Ansible-tagged and structured values to plain builtins."""
        if value is None or isinstance(value, (str, int, float, bool)):
            return value
        if isinstance(value, dict):
            return {str(key): LookupModule._to_plain(item) for key, item in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [LookupModule._to_plain(item) for item in value]
        return str(value)

    def _build_gateway_config(self):
        """Build a GatewayConfig using lookup options, vars, and non-empty env aliases."""
        import os

        from ansible_collections.ansible.platform.plugins.plugin_utils.platform.config import extract_gateway_config

        variables = getattr(self, "_lookup_variables", None) or getattr(getattr(self, "_templar", None), "available_variables", {}) or {}
        raw_kwargs = getattr(self, "_raw_lookup_kwargs", {})
        option_vars = {
            "aap_hostname": ("host", "aap_hostname"),
            "aap_username": ("username", "aap_username"),
            "aap_password": ("password", "aap_password"),
            "aap_token": ("oauth_token", "aap_token"),
            "aap_validate_certs": ("verify_ssl", "aap_validate_certs"),
            "aap_request_timeout": ("request_timeout", "aap_request_timeout"),
            "aap_ca_bundle": ("ca_bundle",),
            "aap_max_retries": ("aap_max_retries",),
            "aap_retry_backoff_factor": ("aap_retry_backoff_factor",),
        }
        task_args = {}
        for canonical, names in option_vars.items():
            for name in names:
                if name in raw_kwargs:
                    value = self._to_plain(raw_kwargs[name])
                elif name in getattr(self, "_options", {}):
                    value = self._to_plain(self._options[name])
                else:
                    value = self._to_plain(self.get_option(name))
                if value not in (None, ""):
                    task_args[canonical] = value
                    break
            if canonical not in task_args:
                for name in names:
                    value = self._to_plain(variables.get(name))
                    if value not in (None, ""):
                        task_args[canonical] = value
                        break

        # Reuse the module-side precedence and empty-environment handling.
        config = extract_gateway_config(task_args=task_args, host_vars={}, environment=os.environ, required=False)
        if not config.base_url:
            config.base_url = "https://localhost/"
        if "aap_ca_bundle" in task_args:
            config.ca_bundle = str(task_args["aap_ca_bundle"])
        return config

    def run(self, terms, variables=None, **kwargs):
        if len(terms) != 1:
            raise AnsibleError("You must pass exactly one endpoint to query")

        self._lookup_variables = variables or {}
        self._raw_lookup_kwargs = dict(kwargs)
        self.set_options(var_options=variables, direct=kwargs)

        # Strip Ansible tagged types before any RPC/pickle boundary.
        # multiprocessing.managers serialises call arguments with pickle, and
        # Ansible explicitly forbids pickling its lazy objects.
        endpoint = str(self._to_plain(terms[0]))
        relative_path = endpoint.removeprefix("/")
        service = "gateway"
        if not relative_path.startswith("api/"):
            resource = relative_path.partition("?")[0].partition("/")[0]
            service = self._to_plain(self.get_option("service")) or _RESOURCE_SERVICES.get(resource, "gateway")
            if service not in _SUPPORTED_SERVICES:
                raise AnsibleError("platform_api lookup: unsupported service %r (expected one of %s)" % (service, ", ".join(sorted(_SUPPORTED_SERVICES))))
        query_params = self._to_plain(self.get_option("query_params"))
        query_params = query_params if isinstance(query_params, dict) else {}
        for key, value in list(query_params.items()):
            if value == []:
                query_params[key] = None
            elif isinstance(value, list) and str(key).endswith("__in"):
                query_params[key] = ",".join(str(item) for item in value)
        return_all = bool(self.get_option("return_all"))
        raw_max_objects = self.get_option("max_objects")
        max_objects = 1000 if raw_max_objects is None else int(raw_max_objects)

        # Delegate all HTTP/SSL work to a fresh manager subprocess so the
        # forked Ansible worker never touches SSL (macOS + Python 3.12 safety).
        try:
            from ansible_collections.ansible.platform.plugins.plugin_utils.manager.process_manager import spawn_ephemeral_client

            gateway_config = self._build_gateway_config()
            # spawn_ephemeral_client expects task_vars for facts; pass empty dict
            # since lookups don't set host facts.
            client, _facts = spawn_ephemeral_client({}, gateway_config)
        except Exception as e:
            raise AnsibleError("platform_api lookup: failed to connect to platform manager: {0}".format(to_native(e)))

        try:
            return_data = client.search_api(
                endpoint=endpoint,
                query_params=query_params,
                return_all=return_all,
                max_objects=max_objects,
                service=service,
            )
        except ValueError as e:
            raise AnsibleError("platform_api lookup: {0}".format(to_native(e)))
        except Exception as e:
            raise AnsibleError("platform_api lookup: API request failed for '{0}': {1}".format(endpoint, to_native(e)))
        finally:
            try:
                result = client.shutdown_manager()
                self._display.vvvv("platform_api: shutdown signal sent to manager: %s" % result)
            except Exception as e:
                self._display.vvvv("platform_api: shutdown RPC failed (manager may have already exited): %s" % e)
            try:
                from ansible_collections.ansible.platform.plugins.plugin_utils.manager.process_manager import ProcessManager

                ProcessManager.terminate_manager_process(getattr(client, "_process", None))
                self._display.vvvv("platform_api: manager process terminated")
            except Exception as e:
                self._display.warning("platform_api: failed to terminate manager process: %s" % e)
            try:
                client.close()
                self._display.vvvv("platform_api: client connection closed")
            except Exception as e:
                self._display.vvvv("platform_api: error closing client connection: %s" % e)

        # --- response validation ---
        if isinstance(return_data, dict) and "results" in return_data:
            list_key = "results"
        elif isinstance(return_data, dict) and "data" in return_data:
            list_key = "data"
        else:
            list_key = None
        if self.get_option("expect_objects") or self.get_option("expect_one"):
            if not (isinstance(return_data, dict) and ("id" in return_data or list_key)):
                raise AnsibleError("Did not obtain a list or detail view at '%s', and expect_objects or expect_one is set to True" % endpoint)

        if self.get_option("expect_one") and list_key:
            if list_key == "results":
                count = return_data.get("count", len(return_data[list_key]))
            else:
                count = (return_data.get("meta") or {}).get("count", len(return_data[list_key]))
            if count != 1:
                raise AnsibleError("Expected one object from endpoint %s, but obtained %s from API" % (endpoint, count))

        if self.get_option("return_ids") and list_key:
            ids = []
            for item in return_data[list_key]:
                if "id" not in item:
                    raise AnsibleError("return_ids requested but endpoint item has no id")
                ids.append(str(item["id"]))
            return_data[list_key] = ids
        elif self.get_option("return_ids") and isinstance(return_data, dict) and "id" in return_data:
            return_data = str(return_data["id"])

        if self.get_option("return_objects") and list_key:
            return return_data[list_key]
        return [return_data]
