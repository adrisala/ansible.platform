#!/usr/bin/env python
# -*- coding: utf-8 -*-
# (c) 2025, Ansible Platform Collection Contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type
from ansible_collections.ansible.platform.plugins.action.base_action import BaseResourceActionPlugin
from ansible_collections.ansible.platform.plugins.plugin_utils.ansible_models.role_definition import AnsibleRoleDefinition


class ActionModule(BaseResourceActionPlugin):
    MODULE_NAME = "role_definition"
    MODEL_CLASS = AnsibleRoleDefinition
    _ENFORCED_EMPTY_STRING_FIELDS = frozenset({"description"})

    # Permissions lists are order-insensitive: the Gateway may return them
    # in alphabetical order regardless of user-specified order.  Without
    # this opt-in, every run would report spurious changes.
    _ORDER_INSENSITIVE_FIELDS = frozenset({"permissions"})

    def _should_update(self, desired_data, current_data):
        desired = dict(desired_data)
        current = dict(current_data)
        if isinstance(desired.get("permissions"), list):
            desired["permissions"] = sorted(set(str(item) for item in desired["permissions"]))
        if isinstance(current.get("permissions"), list):
            current["permissions"] = sorted(set(str(item) for item in current["permissions"]))
        return super()._should_update(desired, current)
