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
        require(node['peers'], 'No peers specified')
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
                require(str(prefix) == item and prefix.subnet_of(net) and local.ip not in prefix
                        and not any(prefix.overlaps(prev) for prev in prefixes),
                        'Unsafe or overlapping AllowedIPs')
                prefixes.append(prefix)


def route(ip):
    return json.loads(run('ip', '-4', '-j', 'route', 'get', ip))[0]


def underlay():
    defaults = json.loads(run('ip', '-4', '-j', 'route', 'show', 'default'))
    require(defaults and all(r['dev'] == spec['management'] for r in defaults),
            'Check the management default route')
    require(run('sysctl', '-n', 'net.ipv4.ip_forward') == '0', 'Unexpected IP forwarding')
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


def links_match():
    link = json.loads(run('ip', '-j', 'addr', 'show', 'dev', dev))[0]
    addresses = [f"{a['local']}/{a['prefixlen']}" for a in link['addr_info'] if a['family'] == 'inet']
    if 'UP' not in link['flags'] or addresses != [node['address']]:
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


def reconcile(apply):
    old = config.read_text() if config.exists() else None
    candidate = spec['template'].replace('@LOCAL_KEY@', private.read_text().strip())
    running, boot = active(), enabled()
    require(not running or old, 'Active service lacks its configuration')
    restart = not running or not exists()
    if not restart:
        old_routes = {p.strip() for line in values(old, 'allowedips') for p in line.split(',')}
        restart = (values(old, 'address') != [node['address']] or old_routes != routes
                   or set().union(*allowed().values()) != routes or not links_match()
                   or (not node['port'] and values(old, 'listenport')))
    sync = not restart and not peers_match()
    if old == candidate and not restart and not sync and boot:
        return 'current'
    payload = stripped(candidate)
    # Parse with the real kernel in a disposable guest namespace, with no external links.
    run('unshare', '--net', 'sh', '-ec',
        'ip link add wgcheck type wireguard; wg setconf wgcheck /dev/stdin', data=payload)
    if not apply:
        return 'pending'
    try:
        if old != candidate:
            atomic(config, candidate)
        if restart:
            run('systemctl', 'restart' if running else 'start', unit)
        elif sync:
            run('wg', 'syncconf', dev, '/dev/stdin', data=payload)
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
    for key in peers:
        stamp = int(stamps[key][0])
        require(stamp > 0 and 0 <= time.time() - stamp <= spec['age'], 'Stale handshake')
        require(len(counters[key]) == 2 and min(map(int, counters[key])) > 0, 'No bidirectional traffic')
        if node['gateway']:
            ip, _, port = endpoints[key][0].partition(':')
            require(ip == spec['nat'] and port.isdecimal() and 0 < int(port) <= 65535,
                    'Unexpected learned NAT endpoint')
    print('Service enabled and active. Routes, peers, UDP endpoints, recent handshakes and RX/TX verified.')


if __name__ == '__main__':
    os.umask(0o077)
    mode = sys.argv[1]
    spec = json.load(sys.stdin)
    validate(spec)
    node = spec['nodes'][spec['name']]
    dev = node['interface']
    unit = f'wg-quick@{dev}.service'
    root = Path('/etc/wireguard')
    require(not root.is_symlink(), 'Unexpected WireGuard directory symlink')
    if mode == 'validate':
        sys.exit(0)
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
    if mode in ('keys', 'read'):
        print(json.dumps(dict(public=own, changed=changed)))
        sys.exit(0)
    require(own == spec['public'], 'Identity changed during deployment')
    peers = dict(zip(values(spec['template'], 'publickey'), node['peers'], strict=True))
    require(len(peers) == len(node['peers']) and own not in peers, 'Invalid public key set')
    expected = {key: set(peer['allowed_ips']) for key, peer in peers.items()}
    routes = set().union(*expected.values())
    if mode == 'verify':
        verify()
    elif mode in ('plan', 'apply'):
        print(reconcile(mode == 'apply'))
