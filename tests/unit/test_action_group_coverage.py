# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from pathlib import Path

import yaml


def test_controller_group_covers_shared_resources():
    runtime = yaml.safe_load((Path(__file__).parents[2] / "meta" / "runtime.yml").read_text())
    controller = set(runtime["action_groups"]["controller"])
    assert {"organization", "team", "user", "role_definition", "role_user_assignment", "role_team_assignment", "settings"} <= controller
