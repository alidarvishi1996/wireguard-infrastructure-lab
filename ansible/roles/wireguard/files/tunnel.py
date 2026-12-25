"""Guest-only WireGuard operations. Never emit command output or key material on errors."""
import base64
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from ipaddress import IPv4Interface, IPv4Network
from pathlib import Path


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def run(*args, data=None, optional=False):
    result = subprocess.run(args, input=data, capture_output=True, text=True, timeout=60)
    if result.returncode and not optional:
        raise SystemExit(f"{args[0]} {args[1]} failed on the guest")
    return result.stdout.strip()


def discover(spec):
    nodes = {h: n for h, n in sorted(spec['nodes'].items()) if n['enabled']}
    hubs = [h for h in nodes if nodes[h]['gateway']]
    require(len(hubs) == 1, 'Expected exactly one enabled gateway')
    hub = hubs[0]
    clients = [h for h in nodes if h != hub]
    require(isinstance(spec['revoked'], list) and all(
        re.fullmatch(r'[A-Za-z0-9+/]{43}=', key) for key in spec['revoked']),
        'Revocations must list exact public keys')
    for host, data in nodes.items():
        require(re.fullmatch('[a-z0-9-]+', host) and type(data['shared']) is bool,
                'Invalid hostname or inter-peer permission')
        require(data['interface'] == nodes[hub]['interface'], 'Inconsistent tunnel interfaces')
        data['targets'] = []

    def prefix(host):
        return f"{IPv4Interface(nodes[host]['address']).ip}/32"

    nodes[hub]['peers'] = [dict(host=h, allowed_ips=[prefix(h)]) for h in clients]
    for name in clients:
        client = nodes[name]
        targets = client.get('partners', [h for h in clients if h != name and client['shared'] and nodes[h]['shared']])
        client['targets'] = [prefix(h).split('/')[0] for h in targets]
        client['peers'] = [dict(host=hub, allowed_ips=[prefix(hub)] + [prefix(h) for h in targets] + client.get('services', []),
                                endpoint=f"{spec['endpoint']}:{nodes[hub]['port']}",
                                persistent_keepalive=client['keepalive'])]
    spec['nodes'] = nodes
    validate(spec)
    return nodes


def validate(spec):
    net = IPv4Network(spec['network'])
    nodes = spec['nodes']
    addresses = {name: IPv4Interface(n['address']) for name, n in nodes.items()}
    require(len({a.ip for a in addresses.values()}) == len(nodes), 'Duplicate tunnel IP')
    require(type(spec['age']) is int and 0 < spec['age'] <= 600, 'Invalid handshake window')
    for name, node in nodes.items():
        local = addresses[name]
        require(re.fullmatch(r'wg[0-9]{1,12}', node['interface']), 'Unsafe interface name')
        require(str(local) == node['address'] and local.ip in net and local.ip not in (net.network_address, net.broadcast_address)
                and local.network.prefixlen == (net.prefixlen if node['gateway'] else 32),
                'Invalid tunnel address or prefix')
        port = node['port']
        if node['gateway']:
            require(type(port) is int and 1 <= port <= 65535, 'Invalid gateway UDP port')
        else:
            require(port is None, 'Client port must be dynamic')
        seen = set()
        prefixes = []
        require(node['gateway'] or node['peers'], 'No peers specified')
        for peer in node['peers']:
            other = peer['host']
            require(other in nodes and other not in seen and
                    nodes[other]['gateway'] != node['gateway'], 'Invalid peer reference')
            seen.add(other)
            require(name in [p['host'] for p in nodes[other]['peers']], 'Missing reverse peer')
            require(set(peer) <= {'host', 'endpoint', 'persistent_keepalive', 'allowed_ips'},
                    'Unexpected peer options')
            if node['gateway']:
                require('endpoint' not in peer and 'persistent_keepalive' not in peer,
                        'Gateway must learn endpoints')
            else:
                require(peer.get('endpoint') == f"{spec['endpoint']}:{nodes[other]['port']}",
                        'Endpoint does not match the WAN listener')
                keep = peer.get('persistent_keepalive', 0)
                require(type(keep) is int and 0 <= keep <= 65535, 'Invalid keepalive')
            require(f"{addresses[other].ip}/32" in peer['allowed_ips'], 'Missing peer host route')
            for item in peer['allowed_ips']:
                prefix = IPv4Network(item)
                internal = (not node['gateway'] and item in node.get('services', [])
                            and any(prefix.subnet_of(IPv4Network(c)) for c in spec.get('private', [])))
                require(str(prefix) == item and (internal or (prefix.prefixlen == 32 and prefix.subnet_of(net)))
                        and local.ip not in prefix
                        and not any(prefix.overlaps(prev) for prev in prefixes),
                        'Unsafe or overlapping AllowedIPs')
                prefixes.append(prefix)


def route(ip):
    return json.loads(run('ip', '-4', '-j', 'route', 'get', ip))[0]


def underlay():
    defaults = json.loads(run('ip', '-4', '-j', 'route', 'show', 'default'))
    require(defaults and all(r['dev'] == spec['management'] and r.get('gateway') == '192.168.121.1' for r in defaults),
            'Check the management default route')
    if not node['gateway'] or mode == 'verify':
        require(run('sysctl', '-n', 'net.ipv4.ip_forward') == str(int(node['gateway'])),
                'Unexpected IP forwarding')
    if node['gateway']:
        home_routes = json.loads(run('ip', '-4', '-j', 'route', 'show', 'table', 'all'))
        require(not any(r.get('dst') == spec['home'] for r in home_routes),
                'Unexpected dedicated home route on the gateway')
    else:
        path = route(spec['endpoint'])
        require(path.get('gateway') == spec['via'] and path['dev'] == spec['device'],
                'Restore the Netplan route to the WAN endpoint')
        run('ping', '-4', '-I', spec['device'], '-c', '2', '-W', '2', spec['endpoint'])


def atomic(path, content, new=False):
    with tempfile.TemporaryDirectory(dir=root) as folder:
        tmp = Path(folder) / path.name
        with tmp.open('x') as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if new:
            os.link(tmp, path)  # Refuse to overwrite even if another writer raced us.
        else:
            os.replace(tmp, path)


def entries(text):
    for line in text.splitlines():
        line = line.partition('#')[0].strip()
        if line and not line.startswith('['):
            key, sep, value = line.partition('=')
            require(sep and key.strip().lower() in {
                'address', 'privatekey', 'listenport', 'publickey', 'allowedips',
                'endpoint', 'persistentkeepalive'}, 'Review unsupported manual directives')
            yield key.strip().lower(), value.strip()


def values(text, name):
    return [v for k, v in entries(text) if k == name]


def show(field):
    return run('wg', 'show', dev, field)


def active():
    return run('systemctl', 'is-active', unit, optional=True) == 'active'


def enabled():
    return run('systemctl', 'is-enabled', unit, optional=True) == 'enabled'


def exists():
    return (Path('/sys/class/net') / dev).exists()


def identity(write):
    changed = False
    for path in (private, public, config):
        require(not path.is_symlink(), 'Refusing key or config symlink')
        if path.exists():
            info = path.stat()
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, 'Unsafe guest file')
            if info.st_uid or info.st_gid or stat.S_IMODE(info.st_mode) != 0o600:
                require(write, 'Expected root ownership and mode 0600')
                os.chown(path, 0, 0)
                path.chmod(0o600)
                changed = True
    embedded = values(config.read_text(), 'privatekey') if config.exists() else []
    require(not config.exists() or len(embedded) == 1, 'Review manual private key')
    if exists():
        require(active() and config.exists() and dev in run('wg', 'show', 'interfaces').split(),
                'Unmanaged interface. Inspect ownership before adoption')
    if private.exists():
        secret = private.read_text().strip()
        require(not embedded or embedded == [secret], 'Conflicting private identities')
    elif embedded:
        secret = embedded[0]
    else:
        require(write and not public.exists() and not exists() and not active(),
                'Cannot recover missing private key')
        secret = run('wg', 'genkey')
    require(re.fullmatch(r'[A-Za-z0-9+/]{43}=', secret)
            and any(base64.b64decode(secret, validate=True)), 'Invalid private key')
    derived = run('wg', 'pubkey', data=secret + '\n')
    require(re.fullmatch(r'[A-Za-z0-9+/]{43}=', derived), 'Invalid public key')
    if public.exists():
        require(public.read_text().strip() == derived, 'Public key mismatch')
    if exists():
        require(show('public-key') == derived, 'Unexpected live identity')
    for path, key in ((private, secret), (public, derived)):
        if not path.exists():
            require(write, 'Key file missing')
            atomic(path, key + '\n', new=True)
            changed = True
    return derived, changed


def table(field):
    return {row.split()[0]: row.split()[1:] for row in show(field).splitlines()}


def allowed():
    return {key: set(items) for key, items in table('allowed-ips').items()}


def peers_match():
    if allowed() != expected or show('fwmark') != 'off':
        return False
    if node['port'] and show('listen-port') != str(node['port']):
        return False
    endpoints = table('endpoints')
    intervals = table('persistent-keepalive')
    for key, peer in peers.items():
        if peer.get('endpoint') and endpoints[key] != [peer['endpoint']]:
            return False
        if intervals[key][0] not in ({str(peer['persistent_keepalive'])}
                                     if peer.get('persistent_keepalive') else {'off', '0'}):
            return False
    return True


def link_ready():
    link = json.loads(run('ip', '-j', 'addr', 'show', 'dev', dev))[0]
    addresses = [f"{a['local']}/{a['prefixlen']}" for a in link['addr_info'] if a['family'] == 'inet']
    if 'UP' not in link['flags'] or addresses != [node['address']]:
        return False
    return True


def links_match():
    if not link_ready():
        return False
    try:
        return all(route(prefix.split('/')[0])['dev'] == dev for prefix in routes)
    except SystemExit:
        return False


def stripped(text):
    with tempfile.TemporaryDirectory(dir=root) as folder:
        path = Path(folder) / config.name
        path.write_text(text)
        return run('wg-quick', 'strip', str(path)) + '\n'


def resolve(keys, declarations, own):
    require(len(keys) == len(declarations) == len(set(keys)) and own not in keys
            and all(re.fullmatch(r'[A-Za-z0-9+/]{43}=', k) for k in keys),
            'Missing or duplicate public identity')
    return dict(zip(keys, declarations, strict=True))


def protect_peers(old, live, desired, revoked, disabled=()):
    """Only retire unknown keys by exact consent or a managed host replacement."""
    require(not set(desired).intersection(revoked), 'Revoked key is still enabled')
    known = set(values(old, 'publickey')) | set(live)
    labels = re.findall(r'(?m)^# managed-peer: ([a-z0-9-]+)\nPublicKey = (\S+)$', old)
    replacements = {key for name, key in labels if name in desired.values() or name in disabled}
    require(not known.difference(desired, revoked, replacements),
            'Unexpected peer removal. Review wg show wg0 peers and wireguard_revoked_keys')


def route_delta(previous):
    # Only exact host routes on this device are ours. Never replace a foreign route.
    if node['gateway']:
        return set(), set()
    actual = json.loads(run('ip', '-4', '-j', 'route', 'show', 'dev', dev))
    present = {str(IPv4Network(r['dst'])) for r in actual if r['dst'] != 'default'
               and 'gateway' not in r and r.get('protocol') != 'kernel'}
    managed = {p for p in previous if '/' in p and
               any(IPv4Network(p).subnet_of(IPv4Network(net))
                   for net in [spec['network'], *spec.get('private', [])])}
    return routes - present, (managed & present) - routes


def reconcile(apply):
    old = config.read_text() if config.exists() else None
    candidate = spec['template'].replace('@LOCAL_KEY@', private.read_text().strip())
    running, boot = active(), enabled()
    require(not running or old, 'Active service lacks its configuration')
    live = allowed() if exists() else {}
    protect_peers(old or '', live, {k: v['host'] for k, v in peers.items()}, spec['revoked'], spec['disabled'])
    restart = not running or not exists() or not link_ready()
    previous = {p.strip() for line in values(old or '', 'allowedips') for p in line.split(',')}
    previous.update(set().union(*live.values()))
    add, remove = (set(), set()) if restart else route_delta(previous)
    sync = not restart and not peers_match()
    if old == candidate and not restart and not sync and boot and not add and not remove and links_match():
        return 'current'
    payload = stripped(candidate)
    # Parse with the real kernel in a disposable guest namespace, with no external links.
    run('unshare', '--net', 'sh', '-ec',
        'ip link add wgcheck type wireguard; wg setconf wgcheck /dev/stdin', data=payload)
    if not apply:
        return 'pending'
    try:
        if restart:
            if old != candidate:
                atomic(config, candidate)
            run('systemctl', 'restart' if running else 'start', unit)
        elif sync:
            run('wg', 'syncconf', dev, '/dev/stdin', data=payload)
        for prefix in sorted(add):
            run('ip', '-4', 'route', 'add', prefix, 'dev', dev)
        for prefix in sorted(remove):
            run('ip', '-4', 'route', 'del', prefix, 'dev', dev)
        if not restart and old != candidate:
            atomic(config, candidate)
        if not boot:
            run('systemctl', 'enable', unit)
        require(active() and enabled() and links_match() and peers_match(), 'Activation failed')
        underlay()
    except (Exception, SystemExit):
        if not running and active():
            run('systemctl', 'stop', unit)
        if old is None:
            config.unlink(missing_ok=True)
        else:
            atomic(config, old)
        if running:
            run('systemctl', 'restart', unit)
        if not boot and enabled():
            run('systemctl', 'disable', unit)
        raise
    return 'updated'


def verify():
    require(enabled() and active() and exists(), 'Check wg-quick service and link')
    require(links_match(), 'Check UP flag, tunnel address and routes')
    require(peers_match(), 'Check listener, public keys, AllowedIPs, endpoint and keepalive')
    stamps = table('latest-handshakes')
    counters = table('transfer')
    endpoints = table('endpoints')
    require(len({tuple(v) for v in endpoints.values()}) == len(peers),
            'Expected distinct learned UDP endpoints')
    for key in peers:
        stamp = int(stamps[key][0])
        require(stamp > 0 and 0 <= time.time() - stamp <= spec['age'], 'Stale handshake')
        require(len(counters[key]) == 2 and min(map(int, counters[key])) > 0, 'No bidirectional traffic')
        if node['gateway']:
            ip, _, port = endpoints[key][0].partition(':')
            require(ip == spec['nat'] and port.isdecimal() and 0 < int(port) <= 65535,
                    'Unexpected learned NAT endpoint')
    print(f'{len(peers)} peer(s). Service enabled and active. Routes, peers, UDP endpoints, recent handshakes and RX/TX verified.')


if __name__ == '__main__':
    os.umask(0o077)
    mode = sys.argv[1]
    spec = json.load(sys.stdin)
    topology = discover(spec)
    if mode == 'validate':
        print(json.dumps(topology))
        sys.exit(0)
    node = spec['nodes'][spec['name']]
    dev = node['interface']
    unit = f'wg-quick@{dev}.service'
    root = Path('/etc/wireguard')
    require(not root.is_symlink(), 'Unexpected WireGuard directory symlink')
    if mode in ("transport", "verify"):
        underlay()
    if mode == "transport":
        sys.exit(0)
    info = root.stat()
    require(info.st_uid == info.st_gid == 0 and stat.S_IMODE(info.st_mode) == 0o700,
            'Check guest WireGuard directory permissions')
    private = root / f'{dev}_private.key'
    public = root / f'{dev}_public.key'
    config = root / f'{dev}.conf'
    lock = os.open(root, os.O_DIRECTORY)
    fcntl.flock(lock, fcntl.LOCK_EX)
    own, changed = identity(mode == 'keys')
    if mode == 'known':
        labels = re.findall(r'(?m)^# managed-peer: ([a-z0-9-]+)\nPublicKey = (\S+)$',
                            config.read_text() if config.exists() else '')
        print(json.dumps(dict(labels)))
        sys.exit(0)
    if mode in ('keys', 'read'):
        print(json.dumps(dict(public=own, changed=changed)))
        sys.exit(0)
    require(own == spec['public'], 'Identity changed during deployment')
    peers = resolve(values(spec['template'], 'publickey'), node['peers'], own)
    expected = {key: set(peer['allowed_ips']) for key, peer in peers.items()}
    routes = set().union(*expected.values())
    if mode == 'verify':
        require(set(values(config.read_text(), 'publickey')) == set(peers),
                'Persistent peer list differs from inventory')
        verify()
    elif mode in ('plan', 'apply'):
        print(reconcile(mode == 'apply'))
