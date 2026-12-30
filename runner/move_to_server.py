"""Moves the assistant from this PC to the server, and turns this PC into its laptop.

    python move_to_server.py root@SERVER --key ~/.ssh/KEY --claude-token FILE [--deploy /opt/alzengebari/deploy]

Nothing secret is printed. The PC's settings are kept as runner.toml.before-server; to go back,
stop the "assistant" service on the server, restore that file and start the runner here.
"""

from __future__ import annotations

import argparse
import io
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOME = Path.home() / ".alzengebari"


def copy_db(name: str) -> bytes:
    """A consistent copy, including what is still in the write-ahead log."""
    src, out = sqlite3.connect(HOME / name), HOME / f"{name}.copy"
    out.unlink(missing_ok=True)
    dst = sqlite3.connect(out)
    src.backup(dst)
    if name == "runner.db":  # the Claude conversation file stays on this PC, so start a new one there
        dst.execute("DELETE FROM state WHERE key = 'session'")
        dst.commit()
    dst.close(), src.close()
    data = out.read_bytes()
    out.unlink()
    return data


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("server")
    p.add_argument("--key", required=True, type=Path)
    p.add_argument("--claude-token", required=True, type=Path)
    p.add_argument("--deploy", default="/opt/alzengebari/deploy")
    a = p.parse_args()
    cfg = tomllib.loads((HOME / "runner.toml").read_text(encoding="utf-8"))
    if cfg.get("role") == "laptop":
        sys.exit("Already moved.")
    claude = "".join(a.claude_token.read_text(encoding="utf-8-sig").split())  # a terminal may wrap it
    if not claude.startswith("sk-ant-oat"):
        sys.exit("That file does not hold a token from `claude setup-token`.")
    ssh = ["ssh", "-i", str(a.key.expanduser()), "-o", "IdentitiesOnly=yes", "-o", "BatchMode=yes", a.server]

    def remote(cmd: str, data: bytes | None = None, check: bool = True) -> str:
        r = subprocess.run([*ssh, f"cd {a.deploy} && {cmd}"], input=data, capture_output=True, timeout=110)
        if check and r.returncode:
            sys.exit(f"Server step failed: {r.stderr.decode(errors='replace')[-600:]}")
        return r.stdout.decode(errors="replace")

    remote("docker image inspect alzengebari-assistant:local > /dev/null")
    token = HOME / "laptop.token"
    if not token.exists():
        token.write_text(secrets.token_hex(32), encoding="utf-8")
    voice = Path(cfg["elevenlabs_key_file"]).read_text(encoding="utf-8-sig").strip()
    server_toml = "\n".join([
        'role = "server"', 'folders = ["/data/work"]', 'link_host = "0.0.0.0"', "link_port = 8791",
        'laptop_token_file = "/data/laptop.token"', 'claude_token_file = "/data/claude.token"',
        'elevenlabs_key_file = "/data/elevenlabs.txt"', f'elevenlabs_voice_id = "{cfg["elevenlabs_voice_id"]}"',
        f'panel_url = "{cfg["panel_url"]}"', ""])

    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "stop.ps1")], check=True)
    files = {"runner.toml": server_toml.encode(), "laptop.token": token.read_bytes(), "claude.token": claude.encode(),
             "elevenlabs.txt": voice.encode(), "runner.db": copy_db("runner.db"), "journal.db": copy_db("journal.db")}
    for name in (".env", "config.yaml", "panel.key", "elevenlabs.json"):
        if (HOME / name).exists():
            files[name] = (HOME / name).read_bytes()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.uid, info.gid = len(data), 0o600, 1000, 1000
            tar.addfile(info, io.BytesIO(data))
    remote("docker compose --profile assistant run --rm -T --no-deps --entrypoint sh assistant "
           "-c 'umask 077; mkdir -p /data/work && tar xf - -C /data'", buf.getvalue())
    remote("docker compose --profile assistant up -d assistant")

    shutil.copy2(HOME / "runner.toml", HOME / "runner.toml.before-server")
    folders = ", ".join(f'"{f}"' for f in cfg["folders"])
    url = cfg["panel_url"].replace("https://", "wss://").rstrip("/") + "/laptop"
    (HOME / "runner.toml").write_text(
        "# This PC works for the assistant on the server.\nrole = \"laptop\"\n"
        "# Folders the assistant may use here. The first one is where it starts.\n"
        f"folders = [{folders}]\nlaptop_token_file = \"{token.as_posix()}\"\nlink_url = \"{url}\"\n", encoding="utf-8")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(HERE / "start.ps1")], check=True)
    print(remote("sleep 12; docker compose --profile assistant ps assistant --format '{{.Status}}'; "
                 "docker compose --profile assistant logs assistant --tail 8 | cut -c1-200"))


if __name__ == "__main__":
    main()
