#  ----------------------------------------------------------------------------
#  "THE BEER-WARE LICENSE" (Revision 42):
#  dkratzert@gmx.de> wrote this file.  As long as you retain
#  this notice you can do whatever you want with this stuff. If we meet some day,
#  and you think this stuff is worth it, you can buy me a beer in return.
#  Dr. Daniel Kratzert
#  ----------------------------------------------------------------------------

import os
import re
import subprocess
import sys
import winreg
from datetime import datetime
from pathlib import Path

application_path = Path(os.path.abspath(__file__)).parent.parent

sys.path.append(str(Path(__file__).parent.parent))
sys.path.append(str(application_path))

from scripts.compile_ui_files import compile_ui
from finalcif.tools.misc import sha512_checksum_of_file
from finalcif import VERSION


def disable_debug(filepath: str):
    pth = Path(filepath)
    file_lst = pth.read_text(encoding="UTF-8", errors='ignore').split("\n")
    for num, line in enumerate(file_lst):
        if line.startswith("DEBUG") or line.startswith("PROFILE"):
            l = line.split()
            print(f"DEBUG/PROFILE.. {l[2]}, {filepath}")
            l[2] = '{}'.format("False")
            file_lst[num] = " ".join(l)
    pth.write_text("\n".join(file_lst), encoding="UTF-8")


def make_shasum(filename):
    sha = sha512_checksum_of_file(filename)
    shafile = Path(f'scripts/Output/FinalCif-setup-x64-v{VERSION}-sha512.sha')
    shafile.unlink(missing_ok=True)
    shafile.write_text(sha)
    print(f"SHA512: {sha}")


def get_innosetup_path() -> str:
    """Find the Inno Setup compiler by querying the Windows registry."""
    registry_keys = [
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1'),
        (winreg.HKEY_LOCAL_MACHINE, r'SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1'),
        (winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Uninstall\Inno Setup 7_is1'),
    ]
    for hkey, subkey in registry_keys:
        try:
            with winreg.OpenKey(hkey, subkey) as key:
                install_location, _ = winreg.QueryValueEx(key, 'InstallLocation')
                compiler = Path(install_location) / 'ISCC.exe'
                if compiler.exists():
                    return str(compiler)
        except OSError:
            continue
    # Fallback to common installation paths
    fallback_paths = [
        Path(r'C:\Program Files (x86)\Inno Setup 7\ISCC.exe'),
        Path(r'C:\Program Files\Inno Setup 7\ISCC.exe'),
        Path(r'D:\Programme\Inno Setup 7\ISCC.exe'),
        Path(r'C:\Program Files (x86)\Inno Setup 6\ISCC.exe'),
        Path(r'C:\Program Files\Inno Setup 6\ISCC.exe'),
        Path(r'D:\Programme\Inno Setup 6\ISCC.exe'),
    ]
    for path in fallback_paths:
        if path.exists():
            return str(path)
    raise FileNotFoundError('Inno Setup compiler (ISCC.exe) not found. Please install Inno Setup 7.')


SIGNTOOL_DIRECTIVE = re.compile(r'^SignTool\s*=\s*sign_sha256\b', re.IGNORECASE)


def is_signing_enabled(iss_file: str | Path) -> bool:
    """Whether the Inno Setup script has an active (uncommented) SignTool=sign_sha256 directive."""
    path = Path(iss_file)
    if not path.exists():
        return False
    for line in path.read_text(encoding='utf-8', errors='ignore').splitlines():
        stripped = line.strip()
        if not stripped.startswith(';') and SIGNTOOL_DIRECTIVE.match(stripped):
            return True
    return False


def make_installer(iss_file: str):
    innosetup_compiler = get_innosetup_path()
    subprocess.run([innosetup_compiler, '/Qp', f'/dMyAppVersion={VERSION}', iss_file], check=False)


def compile_python_files():
    import compileall
    import py_compile
    # legacy=True writes a name.pyc right next to each source (not into __pycache__), so the installer
    # can strip the .py (see finalcif-install_win64.iss) and the interpreter still imports the sibling
    # .pyc. UNCHECKED_HASH keeps those .pyc valid after the installer copies them to fresh mtimes; a
    # timestamp-based .pyc would be considered stale and trigger a slow full recompile on first start.
    mode = py_compile.PycInvalidationMode.UNCHECKED_HASH
    for directory in ('dist', 'finalcif'):
        compileall.compile_dir(dir=directory, workers=2, force=True, quiet=True,
                               legacy=True, invalidation_mode=mode)


if __name__ == '__main__':
    iss_file = 'scripts/finalcif-install_win64.iss'

    os.chdir(application_path)

    if not is_signing_enabled(iss_file):
        print(f"Error: Code signing is disabled. No active 'SignTool=sign_sha256' line found in {iss_file}.\n"
              "Enable it there before building a release.")
        sys.exit(1)

    compile_ui(uic_path=application_path / 'dist/python_dist/Scripts')
    # disable_debug must edit the source BEFORE compile_python_files: the shipped installer is
    # sourceless (only the legacy .pyc are kept), so a .pyc compiled before this edit would ship the
    # old DEBUG/PROFILE values baked in.
    disable_debug('finalcif/appwindow.py')
    compile_python_files()

    make_installer(iss_file)

    exe_output_file = f"scripts/Output/FinalCif-setup-x64-v{VERSION}.exe"
    if Path(exe_output_file).exists():
        make_shasum(exe_output_file)

        print(f'Created version: {VERSION}')
        print(datetime.now().strftime("%d.%m.%Y %H:%M:%S"))

        subprocess.call([exe_output_file, '/SILENT'])
    else:
        print(f"Error: Installer not found at {exe_output_file}. Please check the Inno Setup compilation step.")
