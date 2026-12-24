"""Validate the merged tree, or restore the previous file without SSH."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

target = Path('/etc/netplan/60-lab.yaml')


def run(*args):
    subprocess.run(args, check=True)


if sys.argv[1] == 'validate':
    with tempfile.TemporaryDirectory() as tmp:
        for location in ('lib/netplan', 'etc/netplan', 'run/netplan'):
            source = Path('/') / location
            if source.exists():
                shutil.copytree(source, Path(tmp) / location)
        candidate = Path(tmp) / target.relative_to('/')
        candidate.parent.mkdir(parents=True, exist_ok=True)
        if target.is_symlink() or (target.exists() and 'ens5' in target.read_text()):
            sys.exit('Refusing to replace symlink or management configuration')
        if (Path(tmp) / 'run/netplan/60-lab.yaml').exists():
            sys.exit('Runtime override shadows the lab file')
        candidate.write_text(sys.stdin.read())
        candidate.chmod(0o600)
        run('netplan', 'generate', '--root-dir', tmp)
elif sys.argv[1] == 'restore':
    if sys.argv[2] == 'absent':
        target.unlink(missing_ok=True)
    else:
        shutil.copy2(sys.argv[2], target)
    run('netplan', 'generate')
    run('networkctl', 'reload')
    run('networkctl', 'reconfigure', *sys.argv[3:])
