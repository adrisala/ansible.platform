"""Generic Process Manager - Platform SDK.

Generic process management utilities for spawning and connecting to manager processes.
This module is part of the platform SDK and is not Ansible-specific.
"""

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import stat
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from ..platform.config import GatewayConfig

logger = logging.getLogger(__name__)

# Manager imports can take longer on cold or heavily loaded CI workers.
DEFAULT_STARTUP_MAX_WAIT = 150  # 15 seconds in 0.1-second intervals


@dataclass
class ProcessConnectionInfo:
    """Information needed to connect to a manager process."""

    socket_path: str
    authkey: bytes
    authkey_b64: str


class ProcessManager:
    """
    Generic process manager for spawning and managing manager processes.

    This class handles:
    - Socket path generation
    - Authkey generation
    - Process spawning
    - Process startup waiting

    It's generic and not Ansible-specific, making it reusable for CLI, MCP, etc.
    """

    @staticmethod
    def generate_connection_info(
        identifier: str,
        socket_dir: Optional[Path] = None,
        gateway_config: Optional["GatewayConfig"] = None,
        task_env: Optional[dict] = None,
        owner_pid: Optional[int] = None,
    ) -> ProcessConnectionInfo:
        """
        Generate connection information for a new manager process.

        Args:
            identifier: Unique identifier (e.g., inventory_hostname)
            socket_dir: Directory for socket files (default: tempdir)
            gateway_config: Gateway configuration (optional, for credential- and TLS-aware socket path)
            task_env: Task/play ``environment:`` vars used to resolve the effective CA bundle
            owner_pid: PID of the owning ansible-playbook process for persistent managers

        Returns:
            ProcessConnectionInfo with socket_path and authkey
        """
        logger.info("Generating connection info for identifier: %s", identifier)

        if socket_dir is None:
            socket_dir = ProcessManager.get_socket_dir()
        else:
            socket_dir = ProcessManager.ensure_socket_dir(Path(socket_dir))

        # Keep the UNIX socket name short even when inventory_hostname is long.
        # The namespace marker prevents managers from different containers sharing
        # a mounted temporary directory, while the per-user directory prevents
        # unrelated local users from colliding.
        user_id = os.getuid()
        identifier_hash = hashlib.sha256(str(identifier).encode("utf-8")).hexdigest()[:8]

        if gateway_config:
            identity_hash = ProcessManager.manager_identity_hash(
                gateway_config, task_env=task_env, socket_dir=socket_dir, owner_pid=owner_pid
            )
            socket_path = str(socket_dir / f"manager_{user_id}_{identifier_hash}_{identity_hash}.sock")
            logger.debug("Manager socket identity: uid=%s host=%s hash=%s...", user_id, identifier_hash, identity_hash[:4])
        else:
            socket_path = str(socket_dir / f"manager_{user_id}_{identifier_hash}.sock")
            logger.debug("Manager socket identity: uid=%s host=%s (no gateway config)", user_id, identifier_hash)

        authkey = secrets.token_bytes(32)
        authkey_b64 = base64.b64encode(authkey).decode("utf-8")

        logger.debug("Connection info generated: socket_path=%s, socket_dir=%s, authkey_length=%s", socket_path, socket_dir, len(authkey))

        return ProcessConnectionInfo(socket_path=socket_path, authkey=authkey, authkey_b64=authkey_b64)

    @staticmethod
    def get_socket_dir(kind: str = "persistent") -> Path:
        """Return a private, per-user manager directory."""
        name = "ap" if kind == "ephemeral" else "ansible_platform"
        # Honor an explicitly configured TMPDIR, but use the short /tmp spelling
        # for the platform-provided macOS temp path because it can exceed AF_UNIX
        # limits after symlink expansion.
        configured_tmp = os.environ.get("TMPDIR")
        default_tmp = tempfile.gettempdir()
        base_dir = Path(configured_tmp) if configured_tmp and os.path.abspath(configured_tmp) != os.path.abspath(default_tmp) else Path("/tmp")
        preferred = base_dir / f"{name}_{os.getuid()}"
        try:
            return ProcessManager.ensure_socket_dir(preferred)
        except OSError:
            return ProcessManager.ensure_socket_dir(Path(tempfile.gettempdir()) / f"{name}_{os.getuid()}")

    @staticmethod
    def ensure_socket_dir(socket_dir: Path) -> Path:
        """Create and validate a private manager directory."""
        socket_dir = Path(socket_dir)
        socket_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            os.chmod(socket_dir, 0o700)
        except OSError as exc:
            raise RuntimeError(f"Unable to secure manager directory {socket_dir}: {exc}") from exc
        st = socket_dir.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o700:
            raise RuntimeError(f"Manager directory {socket_dir} must be a user-owned directory with mode 0700")
        return socket_dir

    @staticmethod
    def _identity_key(socket_dir: Path) -> bytes:
        """Load or create the per-user secret used to HMAC socket identities."""
        key_path = ProcessManager.ensure_socket_dir(socket_dir) / ".identity_key"
        try:
            st = key_path.lstat()
            if st.st_uid != os.getuid() or stat.S_IMODE(st.st_mode) != 0o600:
                raise RuntimeError(f"Manager identity key {key_path} is not user-owned and mode 0600")
            key = key_path.read_bytes()
            if len(key) < 32:
                raise RuntimeError(f"Manager identity key {key_path} is invalid")
            return key
        except FileNotFoundError:
            key = secrets.token_bytes(32)
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            fd = os.open(key_path, flags, 0o600)
            try:
                os.write(fd, key)
            finally:
                os.close(fd)
            return key

    @staticmethod
    def _namespace_identity() -> dict:
        """Return namespace markers used to reject sockets from other containers."""
        result = {}
        for name in ("pid", "mnt"):
            try:
                result[name] = os.stat(f"/proc/self/ns/{name}").st_ino
            except OSError:
                result[name] = None
        return result

    @staticmethod
    def process_start_time(pid: int) -> Optional[str]:
        """Return Linux process start time, or None on unsupported systems."""
        try:
            fields = Path(f"/proc/{pid}/stat").read_text().split()
            return fields[21]
        except (OSError, IndexError, ValueError):
            return None

    @staticmethod
    def manager_identity_hash(
        gateway_config: "GatewayConfig",
        task_env: Optional[dict] = None,
        socket_dir: Optional[Path] = None,
        owner_pid: Optional[int] = None,
    ) -> str:
        """Return an opaque, per-user identity for a manager instance.

        The identity includes every setting captured by the child process. A
        per-user HMAC key prevents the socket name from being an offline hash
        oracle for the AAP password.
        """
        socket_dir = ProcessManager.ensure_socket_dir(socket_dir or ProcessManager.get_socket_dir())
        env = ProcessManager.merge_manager_environment(gateway_config, task_env=task_env)
        relevant_env = {
            key: env.get(key, "")
            for key in (
                "REQUESTS_CA_BUNDLE",
                "HTTP_PROXY",
                "HTTPS_PROXY",
                "ALL_PROXY",
                "NO_PROXY",
                "http_proxy",
                "https_proxy",
                "all_proxy",
                "no_proxy",
            )
        }
        identity = {
            "base_url": gateway_config.base_url,
            "username": gateway_config.username or "",
            "password": gateway_config.password or "",
            "oauth_token": gateway_config.oauth_token or "",
            "verify_ssl": bool(gateway_config.verify_ssl),
            "ca_bundle": relevant_env["REQUESTS_CA_BUNDLE"],
            "request_timeout": gateway_config.request_timeout,
            "idle_timeout": gateway_config.idle_timeout,
            "max_retries": gateway_config.max_retries,
            "retry_backoff_factor": gateway_config.retry_backoff_factor,
            "environment": relevant_env,
            "owner_pid": owner_pid if owner_pid is not None else os.getppid(),
            "namespace": ProcessManager._namespace_identity(),
        }
        payload = json.dumps(identity, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
        return hmac.new(ProcessManager._identity_key(socket_dir), payload, hashlib.sha256).hexdigest()[:12]

    @staticmethod
    def is_socket_stale(socket_path: str) -> bool:
        """
        Check whether the manager process that owns this socket is still alive.

        Uses the companion .meta file (written by base_action.py / http.py at
        spawn time) to retrieve the manager PID, then sends signal 0 to check
        liveness without actually signalling the process.

        Returns:
            True  — socket file exists but the owning process is gone (stale).
            False — socket does not exist, or the owning process is still alive.
        """
        import os as _os

        socket_file = Path(socket_path)
        if not socket_file.exists():
            return False  # nothing to check

        meta_path = Path(f"{socket_path}.meta")
        if not meta_path.exists():
            # No meta file means either the socket is from old code that didn't
            # write meta files, or it hasn't been written yet.  Treat as live
            # so we don't destroy a valid socket on upgrade/rollout.
            logger.debug("is_socket_stale: no meta file for %s — treating as live", socket_path)
            return False

        try:
            import json as _json

            meta = _json.loads(meta_path.read_text())
            pid = meta.get("pid")
            if not pid or not str(pid).isdigit():
                logger.warning("is_socket_stale: meta file has no valid pid for %s", socket_path)
                return True

            pid = int(pid)
            current_namespace = ProcessManager._namespace_identity()
            for namespace_name, current_value in current_namespace.items():
                recorded_value = meta.get(f"{namespace_name}_namespace")
                if recorded_value is not None and current_value is not None and int(recorded_value) != int(current_value):
                    logger.warning("is_socket_stale: manager belongs to another %s namespace — stale socket %s", namespace_name, socket_path)
                    return True
            recorded_start = meta.get("pid_start_time")
            current_start = ProcessManager.process_start_time(pid)
            if recorded_start and current_start and str(recorded_start) != str(current_start):
                logger.warning("is_socket_stale: manager PID %s was reused — stale socket %s", pid, socket_path)
                return True
            try:
                _os.kill(pid, 0)  # signal 0 = liveness probe, no side-effects
                return False  # process is alive
            except ProcessLookupError:
                logger.warning("is_socket_stale: manager PID %s is gone — stale socket %s", pid, socket_path)
                return True  # PID doesn't exist
            except PermissionError:
                # PID exists but we can't signal it (different owner / security policy).
                # Treat as live — do NOT delete a socket we can't verify is dead.
                logger.debug("is_socket_stale: cannot probe PID %s (PermissionError) — treating as live", pid)
                return False

        except Exception as e:
            logger.warning("is_socket_stale: error reading meta file %s: %s — treating as live", meta_path, e)
            return False

    @staticmethod
    def write_manager_meta(socket_path: str, data: dict) -> None:
        """Atomically write manager metadata with mode 0600."""
        meta_path = Path(f"{socket_path}.meta")
        ProcessManager.ensure_socket_dir(meta_path.parent)
        fd, temp_path = tempfile.mkstemp(prefix=f".{meta_path.name}.", dir=meta_path.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as meta_file:
                json.dump(data, meta_file)
                meta_file.flush()
                os.fsync(meta_file.fileno())
            os.replace(temp_path, meta_path)
            os.chmod(meta_path, 0o600)
        except Exception:
            try:
                os.close(fd)
            except OSError:
                pass
            Path(temp_path).unlink(missing_ok=True)
            raise

    @staticmethod
    def manager_meta(
        process, authkey_b64: str, gateway_url: str, owner_pid: Optional[int] = None, identifier: Optional[str] = None
    ) -> dict:
        """Build metadata used to validate and clean up a manager socket."""
        namespace = ProcessManager._namespace_identity()
        return {
            "pid": process.pid,
            "pid_start_time": ProcessManager.process_start_time(process.pid),
            "pid_namespace": namespace.get("pid"),
            "mnt_namespace": namespace.get("mnt"),
            "owner_pid": owner_pid,
            "authkey_b64": authkey_b64,
            "gateway_url": gateway_url,
            "identifier": identifier,
        }

    @staticmethod
    def terminate_manager_process(process, timeout: int = 5) -> None:
        """
        Terminate a manager subprocess: SIGTERM first, escalate to SIGKILL if needed.

        Args:
            process: subprocess.Popen object (or any object with poll/terminate/kill/wait).
                     No-op if None or already exited.
            timeout: Seconds to wait for graceful exit before sending SIGKILL.
        """
        if process is None or process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=timeout)
        except Exception as e:
            logger.debug("Error terminating manager process: %s", e)
            try:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=timeout)
            except Exception:
                pass

    @staticmethod
    def cleanup_old_socket(socket_path: str) -> None:
        """
        Clean up an old socket file and its companion .meta file if they exist.

        Args:
            socket_path: Path to socket file
        """
        socket_file = Path(socket_path)
        meta_file = Path(f"{socket_path}.meta")
        identifier = None
        if meta_file.exists():
            try:
                identifier = json.loads(meta_file.read_text()).get("identifier")
            except (OSError, ValueError):
                pass
        if socket_file.exists():
            try:
                socket_file.unlink()
                logger.debug("Removed old socket: %s", socket_path)
            except Exception as e:
                logger.warning("Failed to remove old socket: %s", e)

        if meta_file.exists():
            try:
                meta_file.unlink()
                logger.debug("Removed old meta file: %s", meta_file)
            except Exception as e:
                logger.warning("Failed to remove old meta file: %s", e)

        if identifier:
            for prefix in ("manager_error_", "manager_stderr_", "manager_started_"):
                log_path = meta_file.parent / f"{prefix}{identifier}.log"
                try:
                    log_path.unlink(missing_ok=True)
                except OSError:
                    pass

    @staticmethod
    def spawn_manager_process(
        script_path: Path,
        socket_path: str,
        socket_dir: str,
        identifier: str,
        gateway_config: "GatewayConfig",  # type: ignore
        authkey_b64: str,
        sys_path: Optional[list] = None,
        owner_pid: Optional[int] = None,
        task_env: Optional[dict] = None,
    ) -> subprocess.Popen:
        """
        Spawn a manager process.

        Args:
            script_path: Path to manager process script
            socket_path: Path to Unix socket
            socket_dir: Directory for socket files
            identifier: Unique identifier (e.g., inventory_hostname)
            gateway_config: Gateway configuration
            authkey_b64: Base64-encoded authkey
            sys_path: Python sys.path to pass to child process
            owner_pid: PID of the owner process (manager self-terminates when owner exits)
            task_env: Resolved task-level environment variables (from Ansible task ``environment:``
                block).  Applied on top of ``os.environ`` so playbook-level cert and proxy
                settings reach the manager subprocess even when they are not present in the
                control-node shell environment.

        Returns:
            Popen process object

        Raises:
            RuntimeError: If process fails to start
        """
        logger.info("Spawning manager process for identifier: %s", identifier)
        logger.debug("Script path: %s, socket: %s, gateway: %s", script_path, socket_path, gateway_config.base_url)

        if sys_path is None:
            sys_path = list(sys.path)

        logger.debug("Preparing to spawn with sys.path containing %s entries", len(sys_path))

        # Encode sys.path for passing via environment
        sys_path_json = json.dumps(sys_path)
        sys_path_b64 = base64.b64encode(sys_path_json.encode("utf-8")).decode("utf-8")

        # Build subprocess environment: shell env + task-level overrides + inventory CA bundle.
        env = ProcessManager.merge_manager_environment(gateway_config, task_env=task_env)

        env["ANSIBLE_PLATFORM_SYS_PATH"] = sys_path_b64
        env["ANSIBLE_PLATFORM_AUTHKEY"] = authkey_b64
        if owner_pid is not None:
            # The manager will watch this PID and self-terminate when owner exits.
            env["ANSIBLE_PLATFORM_OWNER_PID"] = str(owner_pid)

        # Credentials and gateway settings travel through the child-only process
        # environment. They must not be command-line arguments because argv is
        # readable by other local users through /proc and ps.
        env.update(
            {
                "ANSIBLE_PLATFORM_GATEWAY_URL": str(gateway_config.base_url),
                "ANSIBLE_PLATFORM_GATEWAY_USERNAME": str(gateway_config.username or ""),
                "ANSIBLE_PLATFORM_GATEWAY_PASSWORD": str(gateway_config.password or ""),
                "ANSIBLE_PLATFORM_GATEWAY_TOKEN": str(gateway_config.oauth_token or ""),
                "ANSIBLE_PLATFORM_GATEWAY_VERIFY_SSL": str(gateway_config.verify_ssl),
                "ANSIBLE_PLATFORM_GATEWAY_REQUEST_TIMEOUT": str(gateway_config.request_timeout),
                "ANSIBLE_PLATFORM_GATEWAY_IDLE_TIMEOUT": str(gateway_config.idle_timeout),
                "ANSIBLE_PLATFORM_GATEWAY_MAX_RETRIES": "" if gateway_config.max_retries is None else str(gateway_config.max_retries),
                "ANSIBLE_PLATFORM_GATEWAY_RETRY_BACKOFF": ""
                if gateway_config.retry_backoff_factor is None
                else str(gateway_config.retry_backoff_factor),
            }
        )

        # Keep argv limited to non-sensitive routing information.
        cmd = [sys.executable, str(script_path), socket_path, socket_dir, identifier]

        logger.debug("Command: %s %s [args: socket_path, socket_dir, identifier, gateway_url, ...]", sys.executable, script_path)

        try:
            process = subprocess.Popen(
                cmd,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,  # Detach from parent
            )
            logger.info("Manager process started successfully with PID: %s", process.pid)
            return process
        except Exception as e:
            logger.error("Failed to start manager process: %s", e)
            import traceback

            logger.error(traceback.format_exc())
            raise RuntimeError(f"Failed to start manager process: {e}") from e

    @staticmethod
    def merge_manager_environment(gateway_config: "GatewayConfig", task_env: Optional[dict] = None) -> dict:
        """Build the manager subprocess environment for TLS and proxy settings.

        Precedence for ``REQUESTS_CA_BUNDLE``:
        1. Existing control-node shell environment
        2. Task/play ``environment:`` block (``task_env``)
        3. Inventory ``aap_ca_bundle`` / aliases when ``verify_ssl`` is enabled
        4. Deprecated ``SSL_CERT_FILE`` → ``REQUESTS_CA_BUNDLE`` shim
        """
        env = os.environ.copy()
        shell_had_requests_ca = "REQUESTS_CA_BUNDLE" in os.environ

        if task_env:
            filtered_task_env = {k: str(v) for k, v in task_env.items() if v is not None}
            if shell_had_requests_ca and "REQUESTS_CA_BUNDLE" in filtered_task_env:
                filtered_task_env = {k: v for k, v in filtered_task_env.items() if k != "REQUESTS_CA_BUNDLE"}
            env.update(filtered_task_env)
            logger.debug("Applied %d task-level environment variable(s) to manager subprocess", len(task_env))

        if gateway_config.verify_ssl and gateway_config.ca_bundle and "REQUESTS_CA_BUNDLE" not in env:
            env["REQUESTS_CA_BUNDLE"] = gateway_config.ca_bundle
            logger.debug("Applied inventory CA bundle to manager subprocess REQUESTS_CA_BUNDLE")

        if env.get("SSL_CERT_FILE") and "REQUESTS_CA_BUNDLE" not in env:
            env["REQUESTS_CA_BUNDLE"] = env["SSL_CERT_FILE"]
            logger.warning(
                "Deprecated: SSL_CERT_FILE is being mapped to REQUESTS_CA_BUNDLE for backward compatibility. "
                "The manager subprocess uses the requests library which reads REQUESTS_CA_BUNDLE, not SSL_CERT_FILE. "
                "Please set REQUESTS_CA_BUNDLE directly in your environment block. "
                "SSL_CERT_FILE support will be removed in a future release."
            )

        return env

    @staticmethod
    def wait_for_process_startup(
        socket_path: str,
        socket_dir: Path,
        identifier: str,
        process: subprocess.Popen,
        max_wait: int = DEFAULT_STARTUP_MAX_WAIT,
    ) -> None:
        """
        Wait for manager process to start and create socket.

        Args:
            socket_path: Path to Unix socket
            socket_dir: Directory for socket files
            identifier: Unique identifier (e.g., inventory_hostname)
            process: Process object to monitor
            max_wait: Maximum number of 0.1s intervals to wait

        Raises:
            RuntimeError: If process fails to start within timeout
        """
        logger.info("Waiting for manager process to create socket: %s (max wait: %ss)", socket_path, max_wait * 0.1)

        for attempt in range(max_wait):
            if Path(socket_path).exists():
                logger.info("Socket created successfully after %ss", attempt * 0.1)
                return
            if process.poll() is not None:
                break
            time.sleep(0.1)
            if attempt % 10 == 0 and attempt > 0:  # Log every second
                logger.debug("Still waiting for socket... (%ss elapsed)", attempt * 0.1)

        # Check if there's an error log
        error_log = socket_dir / f"manager_error_{identifier}.log"
        error_msg = f"Manager failed to start within {max_wait * 0.1} seconds"

        if error_log.exists():
            error_content = error_log.read_text()
            error_msg += f"\n\nManager error log:\n{error_content}"
            error_log.unlink()  # Clean up

        # Check if process is still alive
        returncode = process.poll()
        if returncode is not None:
            error_msg += f"\n\nManager process died (exitcode: {returncode})"

        raise RuntimeError(error_msg)


def _af_unix_available():
    """Return True if AF_UNIX sockets can be created on this system."""
    import socket as _socket

    try:
        s = _socket.socket(_socket.AF_UNIX, _socket.SOCK_STREAM)
        s.close()
        return True
    except (OSError, AttributeError):
        return False


def spawn_ephemeral_client(task_vars, gateway_config, task_env=None):
    """
    Spawn an ephemeral manager process and return (client, None).

    Used when the connection plugin does not support get_client() (e.g. connection: local),
    so the action plugin can still run platform tasks by spawning a short-lived manager.

    On systems where AF_UNIX sockets are unavailable (e.g. sandboxed VMs), falls back to
    DirectHTTPClient which makes HTTP requests directly without a manager process.

    Callers (e.g. action plugin) should prefer connection: ansible.platform.http when
    persistent mode or connection-level config is desired.

    Args:
        task_vars: Ansible task variables (must contain inventory_hostname or default 'localhost').
        gateway_config: Gateway configuration.
        task_env: Optional dict of resolved task-level environment variables.  These are
            overlaid on top of the control-node shell environment so that playbook-level
            ``environment:`` blocks (e.g. SSL_CERT_FILE, REQUESTS_CA_BUNDLE) reach the
            manager subprocess.

    Returns:
        Tuple of (client, None). Facts are never set for ephemeral (local) path.
    """
    import hashlib
    import secrets

    from .rpc_client import ManagerRPCClient

    # Fallback to DirectHTTPClient when AF_UNIX sockets are not available
    if not _af_unix_available():
        logger.info("AF_UNIX sockets unavailable; falling back to DirectHTTPClient for ephemeral connection: local")
        from ansible_collections.ansible.platform.plugins.plugin_utils.platform.direct_client import DirectHTTPClient

        client = DirectHTTPClient(gateway_config)
        client._ephemeral = True
        return (client, None)

    inventory_hostname = task_vars.get("inventory_hostname", "localhost")
    host_hash = hashlib.sha256(inventory_hostname.encode()).hexdigest()[:4]

    # Use a per-invocation time suffix so each ephemeral manager gets a UNIQUE
    # socket path.  Without this, orphaned managers from prior tasks (which are
    # never explicitly killed for connection: local) hold a reference to the
    # same socket path.  When those orphans eventually exit, Python's
    # SocketListener._unlink finalizer calls os.unlink(socket_path) — deleting
    # the *current* task's socket file and causing FileNotFoundError in
    # ManagerRPCClient._incref() even though connect() succeeded moments before.
    task_suffix = secrets.token_hex(8)
    identifier = f"e{host_hash}{task_suffix}"

    socket_dir = ProcessManager.get_socket_dir("ephemeral")

    conn_info = ProcessManager.generate_connection_info(identifier=identifier, socket_dir=socket_dir, gateway_config=gateway_config, task_env=task_env)
    socket_path = conn_info.socket_path
    authkey = conn_info.authkey
    script_path = Path(__file__).parent / "manager_process.py"
    if not script_path.exists():
        raise FileNotFoundError(f"Manager process script not found at: {script_path}")

    process = ProcessManager.spawn_manager_process(
        script_path=script_path,
        socket_path=socket_path,
        socket_dir=str(socket_dir),
        identifier=identifier,
        gateway_config=gateway_config,
        authkey_b64=conn_info.authkey_b64,
        sys_path=list(sys.path),
        # Pass ansible-playbook's PID so the manager self-terminates when the
        # playbook exits.  This prevents accumulation of orphaned manager
        # processes across successive test runs.
        owner_pid=os.getppid(),
        task_env=task_env,
    )
    ProcessManager.write_manager_meta(
        socket_path,
        ProcessManager.manager_meta(
            process, conn_info.authkey_b64, gateway_config.base_url, owner_pid=os.getppid(), identifier=identifier
        ),
    )
    ProcessManager.wait_for_process_startup(socket_path=socket_path, socket_dir=socket_dir, identifier=identifier, process=process)

    client = ManagerRPCClient(gateway_config.base_url, socket_path, authkey)
    client._ephemeral = True
    client.socket_path = socket_path
    client._process = process
    client._authkey_b64 = conn_info.authkey_b64
    client._gateway_url = gateway_config.base_url
    logger.info("Ephemeral manager spawned for connection: local at %s", gateway_config.base_url)
    return (client, None)
