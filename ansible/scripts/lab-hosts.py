"""Resolve explicit Vagrant targets without starting any machines."""
import json
import re
import subprocess
import sys
from pathlib import Path

inventory = json.loads(subprocess.check_output(
    ['ansible-inventory', '--list'], cwd=Path(__file__).resolve().parents[1]))
clients = inventory['clients']['hosts']
if (not clients or any(not re.fullmatch('client-[a-z0-9-]+', name) for name in clients)
        or inventory['routers']['hosts'] != ['router']
        or inventory['gateways']['hosts'] != ['gateway']):
    sys.exit('Check active inventory groups before provisioning')
if len(sys.argv) > 1:
    name = sys.argv[1]
    if (name not in clients or name not in inventory['wireguard_clients']['hosts']
            or inventory['_meta']['hostvars'][name].get('wireguard_enabled') is not True):
        sys.exit('Specify an enabled inventory client using CLIENT=client-name')
print(*sorted(clients), 'router', 'gateway', sep='\n')
