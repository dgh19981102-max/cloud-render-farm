"""Zero-dependency native SSH/SCP remote cloud render orchestration."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
from typing import Any

from .config import FarmNode


def _base_ssh_args(node: FarmNode) -> list[str]:
    args = [
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=20",
        "-p", str(node.port),
    ]
    if node.identity_file:
        args.extend(["-i", str(Path(node.identity_file).expanduser())])
    return args


def _base_scp_args(node: FarmNode) -> list[str]:
    args = [
        "-o", "StrictHostKeyChecking=accept-new",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=20",
        "-P", str(node.port),
    ]
    if node.identity_file:
        args.extend(["-i", str(Path(node.identity_file).expanduser())])
    return args


def run_ssh(node: FarmNode, remote_cmd: str, *, timeout: int = 600) -> str:
    """Execute a command on the remote cloud node and return stdout."""
    cmd = ["ssh", *_base_ssh_args(node), f"{node.user}@{node.host}", remote_cmd]
    proc = subprocess.run(cmd, text=True, capture_output=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError(f"SSH command failed (rc={proc.returncode}):\n{proc.stderr.strip()}")
    return proc.stdout


def upload_path(node: FarmNode, local_path: str | Path, remote_path: str, *, recursive: bool = False) -> None:
    """Upload a local file or directory to the cloud render node via SCP."""
    cmd = ["scp", *_base_scp_args(node)]
    if recursive:
        cmd.append("-r")
    cmd.extend([str(local_path), f"{node.user}@{node.host}:{remote_path}"])
    proc = subprocess.run(cmd, text=True, capture_output=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"SCP upload failed: {proc.stderr.strip()}")


def download_file(node: FarmNode, remote_path: str, local_path: str | Path) -> None:
    """Download a rendered artifact from the cloud node via SCP."""
    Path(local_path).parent.mkdir(parents=True, exist_ok=True)
    cmd = ["scp", *_base_scp_args(node), f"{node.user}@{node.host}:{remote_path}", str(local_path)]
    proc = subprocess.run(cmd, text=True, capture_output=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(f"SCP download failed: {proc.stderr.strip()}")


def probe_node(node: FarmNode) -> dict[str, Any]:
    """Inspect remote cloud node CPU, RAM, disk, and ffmpeg availability."""
    script = (
        "python3 -c 'import json, os, shutil, pathlib; "
        "cpu=\"unknown\"; "
        "[cpu:=l.split(\":\",1)[1].strip() for l in pathlib.Path(\"/proc/cpuinfo\").read_text().splitlines() if l.lower().startswith(\"model name\")][:1]; "
        "mem=[int(l.split()[1]) for l in pathlib.Path(\"/proc/meminfo\").read_text().splitlines() if l.startswith(\"MemTotal:\")][0]; "
        "print(json.dumps({\"cpu_model\": cpu, \"vcpus\": os.cpu_count(), \"ram_gb\": round(mem/1048576, 1), \"ffmpeg\": bool(shutil.which(\"ffmpeg\"))}))'"
    )
    out = run_ssh(node, script, timeout=30).strip()
    return json.loads(out)
