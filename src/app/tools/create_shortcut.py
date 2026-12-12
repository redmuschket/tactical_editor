# -*- coding: utf-8 -*-
"""Ярлык запуска «Тактика — редактор схем».

Запуск:  python code\\tactical_editor\\src\\app\\tools\\create_shortcut.py [--desktop]
Ярлык создаётся в корне проекта (и на рабочем столе с ключом --desktop).
"""
import base64
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
APP = TOOLS.parent                                  # src/app
ROOT = APP.parents[3]                               # корень проекта
SCRIPT = APP / "tactical_app.py"
ICON = APP / "assets" / "app_icon.ico"
LINK_NAME = "Тактика — редактор схем.lnk"


def pythonw() -> Path:
    """pythonw рядом с текущим интерпретатором — окно без консоли."""
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return candidate if candidate.is_file() else exe


def _powershell(script: str) -> None:
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-EncodedCommand", encoded], check=True, capture_output=True)


def main():
    interp = pythonw()
    links = [ROOT / LINK_NAME]
    if "--desktop" in sys.argv:
        links.append(Path.home() / "Desktop" / LINK_NAME)

    for link in links:
        script = f"""
$W = New-Object -ComObject WScript.Shell
$s = $W.CreateShortcut('{link}')
$s.TargetPath = '{interp}'
$s.Arguments = '"{SCRIPT}"'
$s.WorkingDirectory = '{APP}'
$s.IconLocation = '{ICON},0'
$s.Description = 'Тактика — редактор схем'
$s.WindowStyle = 1
$s.Save()
"""
        _powershell(script)
        print("ярлык:", link)
    print("цель:", interp, SCRIPT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
