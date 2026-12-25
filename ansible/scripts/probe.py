"""Guest-only bounded checks. A timeout alone cannot prove a policy drop."""
import json
import socket
import subprocess
import sys
import uuid


def counters(doc):
    return {r['comment']: expr['counter']['packets']
            for record in doc['nftables'] if (r := record.get('rule', {})).get('comment')
            for expr in r['expr'] if 'counter' in expr}


def probe(test, dev, source):
    dest, port = test['address'], test['port']
    path = json.loads(subprocess.check_output(['ip', '-4', '-j', 'route', 'get', dest]))[0]
    result = dict(source=source, host=test['host'], target=dest, port=port, protocol=test['protocol'])
    if path['dev'] != dev:
        if test['allow']:
            sys.exit(f'FAIL missing VPN route to {dest}')
        return dict(result, status='SKIPPED no tunnel route, firewall not exercised')
    if path.get('prefsrc') != source:
        sys.exit(f'FAIL incorrect preferred source for {dest}')
    if not port:
        ping = subprocess.run(['ping', '-4', '-I', dev, '-c', '2', '-W', '2', dest], capture_output=True)
        if ping.returncode not in (0, 1):
            sys.exit('FAIL ICMP probe error')
        reached = ping.returncode == 0
    else:
        with socket.socket() as sock:
            sock.settimeout(3)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, dev.encode())
            sock.bind((source, 0))
            try:
                sock.connect((dest, port))
                reached = True
            except TimeoutError:
                reached = False
            except ConnectionRefusedError:
                sys.exit(f'FAIL {dest}:{port} refused rather than filtered')
    if reached != test['allow']:
        sys.exit(f"FAIL {source} to {dest} {test['protocol']} {port}, reached={reached}")
    if not reached:
        return dict(result, status='EXPECTED DENIAL', label=test['label'])
    if port and port != 22:
        trace = uuid.uuid4().hex
        body = subprocess.check_output(['curl', '--noproxy', '*', '--interface', dev, '-sS',
            '--max-time', '5', '-w', '%{http_code}', f'http://{dest}:{port}/?trace={trace}'], text=True)
        if not body.endswith('200') or f'data-service="{test["service"]}"' not in body:
            sys.exit('FAIL unexpected status or landing page')
        result['trace'] = trace
    return dict(result, status='PASS')


if __name__ == '__main__':
    data = json.load(sys.stdin)
    if 'counters' in sys.argv:
        before = counters(data['before'])
        after = counters(json.loads(subprocess.check_output(['nft', '-j', 'list', 'chain', 'ip', 'lab_vpn', 'forward'])))
        for result in data['results']:
            if 'label' in result and after[result['label']] <= before[result['label']]:
                sys.exit('FAIL no matching gateway drop for ' + result['label'])
    else:
        print(json.dumps([probe(t, data['dev'], data['source']) for t in data['tests']]))
