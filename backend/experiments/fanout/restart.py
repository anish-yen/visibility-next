"""Launch disposable Postgres on loopback. Two Python processes share only the database."""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path
from uuid import uuid4

bin_dir = Path(find_spec("pgserver").origin).parent / "pginstall/bin"
with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    data = root / "data"
    pw = secrets.token_hex(24)
    (root/"pw").write_text(pw+"\n")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    subprocess.run([bin_dir/"initdb", "-D", data, "-U", "demo", "-A", "scram-sha-256",
                    "--pwfile", root/"pw", "-E", "UTF8", "--no-locale"], check=True, stdout=sys.stderr)
    ctl = [bin_dir/"pg_ctl", "-D", data, "-w"]
    subprocess.run(ctl + ["-l", root/"server.log", "-o",
                   f"-h 127.0.0.1 -p {port} -c unix_socket_directories=''", "start"],
                   check=True, stdout=sys.stderr)
    try:
        thread = str(uuid4())
        env = dict(os.environ, DEMO_DB=f"postgresql://demo:{pw}@127.0.0.1:{port}/postgres")
        for action in ["pause", "resume"]:
            subprocess.run([sys.executable, str(Path(__file__).with_name("demo.py")),
                            "--phase", action, "--thread", thread], check=True, env=env)
    finally:
        subprocess.run(ctl + ["stop", "-m", "fast"], check=True, stdout=sys.stderr)
