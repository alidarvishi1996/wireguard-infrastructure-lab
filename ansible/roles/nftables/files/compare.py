"""Compare kernel-normalized policy in a disposable guest namespace."""
import json
import subprocess
import sys


def canonical(raw):
    objects = []
    for item in json.loads(raw)['nftables']:
        if 'metainfo' in item:
            continue
        obj = next(iter(item.values()))
        obj.pop('handle', None)
        if 'set' in item and 'elem' in obj:
            obj['elem'] = sorted(obj['elem'], key=str)
        for expression in obj.get('expr', []):
            if 'counter' in expression:
                expression['counter'] = None
        objects.append(item)
    return objects


cmd = ['nft', '-j', 'list', 'table', 'ip', 'lab_vpn']
candidate = subprocess.check_output(['unshare', '--net', 'sh', '-ec',
    'nft -f -; nft -j list table ip lab_vpn'], input=sys.stdin.buffer.read())
actual = subprocess.run(cmd, capture_output=True)
if actual.returncode:
    if b'No such file' not in actual.stderr:
        sys.exit('Unable to inspect gateway policy')
    print('absent')
else:
    print('current' if canonical(actual.stdout) == canonical(candidate) else 'different')
