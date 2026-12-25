"""Offline public-inventory tests. Do not call wg, nft or contact guests."""
import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[1] / 'ansible'
ROLE = ROOT / 'roles/wireguard'
sys.path.insert(0, str(ROLE / 'files'))
import tunnel


def fixture():
    # Stable examples remain runnable after real onboarding or revocation.
    nodes = {}
    for name, address in [('gateway', '172.16.30.1/24'), ('client-admin', '172.16.30.6/32'),
                          ('client-dev', '172.16.30.100/32')]:
        hub = name == 'gateway'
        nodes[name] = dict(address=address, interface='wg0', gateway=hub, enabled=True,
                           port=41194 if hub else None, keepalive=25, shared=not hub)
    return dict(nodes=nodes, network='172.16.30.0/24', endpoint='10.250.20.10', revoked=[], age=180)


class Policy(unittest.TestCase):
    def setUp(self):
        self.spec = fixture()
        self.nodes = self.spec['nodes']

    def test_one(self):
        del self.nodes['client-dev']
        nodes = tunnel.discover(self.spec)
        self.assertEqual(len(nodes['gateway']['peers']), 1)
        self.assertEqual(nodes['client-admin']['targets'], [])

    def test_two(self):
        nodes = tunnel.discover(self.spec)
        self.assertEqual(nodes['client-admin']['peers'][0]['allowed_ips'],
                         ['172.16.30.1/32', '172.16.30.100/32'])
        self.assertEqual(nodes['client-dev']['targets'], ['172.16.30.6'])
        self.assertEqual([p['allowed_ips'] for p in nodes['gateway']['peers']],
                         [['172.16.30.6/32'], ['172.16.30.100/32']])

    def test_third_defaults_to_gateway_only(self):
        self.nodes['client-sre'] = dict(self.nodes['client-dev'], address='172.16.30.101/32', shared=False)
        nodes = tunnel.discover(self.spec)
        self.assertEqual(len(nodes['gateway']['peers']), 3)
        self.assertEqual(nodes['client-sre']['targets'], [])
        self.assertNotIn('172.16.30.101', nodes['client-dev']['targets'])

    def test_disabled(self):
        self.nodes['client-dev']['enabled'] = False
        self.assertNotIn('client-dev', tunnel.discover(self.spec))
        self.assertFalse(self.nodes['client-admin']['targets'])

    def test_duplicates(self):
        self.nodes['client-dev']['address'] = self.nodes['client-admin']['address']
        self.assertRaises(SystemExit, tunnel.discover, self.spec)

    def test_invalid_prefixes(self):
        tunnel.discover(self.spec)
        for prefix in ('0.0.0.0/0', '172.16.30.128/25', '10.250.20.10/32', '192.168.121.1/32'):
            bad = copy.deepcopy(self.spec)
            bad['nodes']['client-admin']['peers'][0]['allowed_ips'].append(prefix)
            self.assertRaises(SystemExit, tunnel.validate, bad)

    def test_missing_and_duplicate_keys(self):
        self.assertRaises(SystemExit, tunnel.resolve, [], [{}], 'self')
        self.assertRaises(SystemExit, tunnel.resolve, ['same', 'same'], [{}, {}], 'self')

    def test_removal_requires_consent(self):
        for old, live in [('PublicKey = old', {}), ('', {'old': set()})]:
            self.assertRaises(SystemExit, tunnel.protect_peers, old, live, {}, [])
            tunnel.protect_peers(old, live, {}, ['old'])
        old = '# managed-peer: client-dev\nPublicKey = old\n'
        tunnel.protect_peers(old, {}, {'new': 'client-dev'}, [])
        self.assertRaises(SystemExit, tunnel.protect_peers, old, {}, {'new': 'client-admin'}, [])

    def test_deterministic(self):
        other = copy.deepcopy(self.spec)
        other['nodes'] = dict(reversed(other['nodes'].items()))
        self.assertEqual(tunnel.discover(self.spec), tunnel.discover(other))

    def test_route_delta(self):
        state = dict(node={'gateway': False}, routes={'172.16.30.1/32'}, dev='wg0', spec=self.spec)
        with patch.dict(vars(tunnel), state), patch.object(tunnel, 'run', return_value=
                '[{"dst":"172.16.30.100"},{"dst":"172.16.30.200"}]'):
            self.assertEqual(tunnel.route_delta({'172.16.30.100/32'}),
                             ({'172.16.30.1/32'}, {'172.16.30.100/32'}))

    def test_templates(self):
        env = Environment(undefined=StrictUndefined, trim_blocks=True)
        nodes = tunnel.discover(self.spec)
        hosts = {h: dict(wg_public='PUBLIC-' + h, wireguard_address=n['address'], wg_pairs=n['targets'])
                 for h, n in nodes.items()}
        for host, node in nodes.items():
            args = dict(wg_public_map={k: v["wg_public"] for k, v in hosts.items()}, wireguard_address=node['address'], wireguard_peers=node['peers'])
            if node['gateway']:
                args['wireguard_listen_port'] = node['port']
            out = env.from_string((ROLE / 'templates/wg.conf.j2').read_text()).render(**args)
            self.assertEqual(out.count('[Peer]'), len(node['peers']))
            self.assertEqual('Endpoint =' in out, not node['gateway'])
            self.assertEqual('PersistentKeepalive =' in out, not node['gateway'])
            self.assertIn('@LOCAL_KEY@', out)
        rules = env.from_string((ROOT / 'roles/nftables/templates/vpn.nft.j2').read_text()).render(
            vpn_denials=[], vpn_sets={}, vpn_ruleset=[], wireguard_interface='wg0',
            vpn_links=[dict(src=n['address'].split('/')[0], dst=t) for n in nodes.values() for t in n['targets']],
            wireguard_network='172.16.30.0/24')
        self.assertEqual(rules.count(' accept'), 2)
        self.assertIn('policy drop', rules)
        self.assertNotIn('masquerade', rules)
