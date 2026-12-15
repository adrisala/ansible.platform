#!/usr/bin/env python
# -*- coding: utf-8 -*-
# (c) 2025, Ansible Platform Collection Contributors
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)
from __future__ import absolute_import, division, print_function

__metaclass__ = type
from ansible_collections.ansible.platform.plugins.action.base_action import BaseResourceActionPlugin
from ansible_collections.ansible.platform.plugins.plugin_utils.ansible_models.feature_flag import AnsibleFeatureFlag


class ActionModule(BaseResourceActionPlugin):
    MODULE_NAME = "feature_flag"
    MODEL_CLASS = AnsibleFeatureFlag
    _UNSUPPORTED_OPERATIONS = frozenset({"create", "delete"})
    _PRESERVE_OUTPUT_FIELDS = frozenset({
        "ui_name", "condition", "required", "support_level", "visibility",
        "toggle_type", "description", "support_url", "labels", "state",
    })

    def _format_resource_output(self, manager_result, argspec):
        output, extra = super()._format_resource_output(manager_result, argspec)
        if "state" in manager_result:
            output["state"] = manager_result["state"]
        return output, extra
