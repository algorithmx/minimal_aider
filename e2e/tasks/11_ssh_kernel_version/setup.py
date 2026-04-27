"""Setup: launch the local SSH test container and seed the output file."""

import socket
import subprocess
import sys
import time
from pathlib import Path


CONTAINER_NAME = "minimal-aider-e2e-ssh"
IMAGE_NAME = "e2e-centos7-ssh-key:latest"
HOST = "127.0.0.1"
PORT = 2222


def _run(*args):
	return subprocess.run(args, capture_output=True, text=True, check=False)


def _wait_for_port(host: str, port: int, timeout: float = 10.0) -> bool:
	deadline = time.time() + timeout
	while time.time() < deadline:
		try:
			with socket.create_connection((host, port), timeout=1.0):
				return True
		except OSError:
			time.sleep(0.2)
	return False


def main() -> int:
	workdir = Path(sys.argv[1])
	workdir.mkdir(parents=True, exist_ok=True)
	(workdir / "kernel_version.txt").write_text("")

	image_check = _run("docker", "image", "inspect", IMAGE_NAME)
	if image_check.returncode != 0:
		sys.stderr.write(f"Missing Docker image: {IMAGE_NAME}\n")
		return 1

	existing = _run("docker", "ps", "-a", "--format", "{{.Names}}")
	if existing.returncode == 0 and CONTAINER_NAME in existing.stdout.splitlines():
		_run("docker", "rm", "-f", CONTAINER_NAME)

	started = _run(
		"docker", "run", "-d",
		"--name", CONTAINER_NAME,
		"-p", f"{HOST}:{PORT}:22",
		IMAGE_NAME,
	)
	if started.returncode != 0:
		sys.stderr.write(started.stderr)
		return 1

	if not _wait_for_port(HOST, PORT):
		sys.stderr.write(f"SSH test container did not become ready on {HOST}:{PORT}\n")
		return 1

	return 0


if __name__ == "__main__":
	sys.exit(main())
