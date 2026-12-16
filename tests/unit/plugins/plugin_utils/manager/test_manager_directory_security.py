# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for manager socket-directory and metadata security."""

import os
import stat

import pytest

from ansible_collections.ansible.platform.plugins.plugin_utils.manager.process_manager import ProcessManager


def test_socket_directory_is_private(tmp_path):
    socket_dir = ProcessManager.ensure_secure_socket_dir(tmp_path / "manager")

    assert socket_dir.stat().st_uid == os.getuid()
    assert stat.S_IMODE(socket_dir.stat().st_mode) == 0o700


def test_metadata_is_written_user_only(tmp_path):
    metadata = tmp_path / "manager.meta"

    ProcessManager.write_private_metadata(str(metadata), {"authkey_b64": "secret"})

    assert stat.S_IMODE(metadata.stat().st_mode) == 0o600


def test_foreign_owned_socket_directory_is_rejected(tmp_path, monkeypatch):
    socket_dir = tmp_path / "manager"
    monkeypatch.setattr(os, "getuid", lambda: 999999)

    with pytest.raises(PermissionError, match="not owned"):
        ProcessManager.ensure_secure_socket_dir(socket_dir)
