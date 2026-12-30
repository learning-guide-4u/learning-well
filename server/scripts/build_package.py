"""Make one file that installs the whole of Lumi, with its screens: `dist/lumi_server-....whl`.

Build the screens first, with `npm.cmd run build` in the folder `client`. Everything after the name
of this script is passed on to pip.
"""

import shutil
import subprocess
import sys
from pathlib import Path

SERVER = Path(__file__).resolve().parent.parent
BUILT = SERVER.parent / "client" / "dist"
WEB = SERVER / "app" / "web"


def main() -> int:
    if not (BUILT / "index.html").is_file():
        print("The screens are missing. Run first, in the folder client: npm.cmd run build")
        return 2
    shutil.rmtree(WEB, ignore_errors=True)
    shutil.rmtree(SERVER / "build", ignore_errors=True)  # It would bring back deleted files.
    shutil.copytree(BUILT, WEB)
    try:
        command = [sys.executable, "-m", "pip", "wheel", str(SERVER), "--no-deps"]
        command += ["--wheel-dir", str(SERVER / "dist"), *sys.argv[1:]]
        return subprocess.run(command, check=False).returncode
    finally:
        shutil.rmtree(WEB, ignore_errors=True)  # Otherwise Lumi would show an old copy from here.


if __name__ == "__main__":
    sys.exit(main())
