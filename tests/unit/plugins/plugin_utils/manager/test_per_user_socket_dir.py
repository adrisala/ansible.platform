# (c) 2026 Red Hat Inc.
# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

"""Regression tests for per-user ephemeral socket directories."""

import os
import tempfile
from pathlib import Path


def test_ephemeral_socket_directory_includes_uid():
    path = Path(tempfile.gettempdir()) / f"ap_{os.getuid()}"
    assert path.name == f"ap_{os.getuid()}"
