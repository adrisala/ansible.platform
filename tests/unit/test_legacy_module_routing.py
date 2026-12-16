# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from pathlib import Path

import yaml


def test_legacy_module_routes_are_declared():
    runtime = yaml.safe_load((Path(__file__).parents[2] / "meta" / "runtime.yml").read_text())
    routes = runtime["plugin_routing"]["module"]
    assert routes["credential"]["redirect"] == "ansible.platform.controller_credential"
    assert routes["activation"]["redirect"] == "ansible.platform.rulebook_activation"
    assert routes["project_info"]["redirect"] == "ansible.platform.eda_project"


def test_gateway_api_lookup_redirect_preserved():
    runtime = yaml.safe_load((Path(__file__).parents[2] / "meta" / "runtime.yml").read_text())
    lookup = runtime["plugin_routing"]["lookup"]
    assert lookup["gateway_api"]["redirect"] == "ansible.platform.platform_api"
