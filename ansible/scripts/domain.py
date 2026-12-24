"""Read the running domain by Vagrant UUID, independently of SSH."""
import json
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

root = Path(__file__).resolve().parents[2]
host = sys.argv[1]
domain = uuid.UUID((root / '.vagrant/machines' / host / 'libvirt/id').read_text().strip())
xml = subprocess.check_output(['virsh', '--readonly', '-c', 'qemu:///system',
                               'dumpxml', str(domain)])
tree = ET.fromstring(xml)
if tree.get('id') is None or tree.get('type') != 'kvm':
    sys.exit(f'{host}: expected running KVM domain {domain}')
links = tree.findall('./devices/interface')
macs = {link.find('source').attrib['network']: link.find('mac').attrib['address']
        for link in links}
if len(macs) != len(links):
    sys.exit(f'{host}: duplicate network attachment')
print(json.dumps(macs))
