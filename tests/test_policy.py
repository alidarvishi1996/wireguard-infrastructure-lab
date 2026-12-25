"""Policy mutations run in memory without any network commands."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'ansible'
sys.path[:0] = [str(A / 'inventory'), str(A / 'roles/wireguard/files')]
import lab
import yaml
import tunnel


def fixture():
    path = ROOT / 'tests/fixtures/policy.yml'
    return yaml.load(path.read_text(), Loader=lab.UniqueLoader)


class Access(unittest.TestCase):
    def setUp(self):
        self.data = fixture()
        self.dev = self.data['clients']['client-dev']

    def build(self, focus=''):
        inventory, machines = lab.compile_lab(self.data, focus)
        self.vars = inventory['lab']['vars']
        self.hosts = inventory['_meta']['hostvars']
        self.machines = machines
        template = (A / 'roles/nftables/templates/vpn.nft.j2').read_text()
        self.firewall = Environment(undefined=StrictUndefined).from_string(template).render(**self.vars)
        self.spec = dict(network=self.vars['wireguard_network'], nodes=self.vars['wg_nodes'],
                         age=180, revoked=[], private=self.vars['private_prefixes'],
                         endpoint=self.vars['gateway_wan'])
        self.nodes = tunnel.discover(self.spec)

    def test_live_declarations(self):
        lab.compile_lab(lab.load())

    def test_duplicate_groups(self):
        self.dev['groups'].append(self.dev['groups'][0])
        self.assertRaises(ValueError, lab.compile_lab, self.data)

    def test_matrix(self):
        self.build()
        for host, flags in [('client-admin', [True, False, True]), ('client-dev', [False, False, True])]:
            self.assertEqual([x['allow'] for x in self.hosts[host]['access_tests']], flags)
            self.assertIn('10.250.40.20/32', self.nodes[host]['peers'][0]['allowed_ips'])
        self.assertIn('ip daddr @web_users tcp sport 80 ct direction reply ct state established', self.firewall)
        self.assertNotIn('masquerade', self.firewall)
        self.assertEqual(self.hosts['frontier']['network_interfaces'][0]['routes'],
                         [dict(to='172.16.30.0/24', via='10.250.40.10')])
        self.assertNotIn('backend', self.hosts)

    def test_group_updates_and_route_removal(self):
        self.dev['groups'].append('admins')
        self.build()
        self.assertTrue(self.hosts['client-dev']['access_tests'][0]['allow'])
        self.dev['groups'] = []
        self.build()
        self.assertNotIn(self.dev['vpn'], self.vars['vpn_sets']['web_users'])
        self.assertFalse(self.nodes['client-dev']['services'])
        with patch.dict(vars(tunnel), dict(spec=self.spec, node=self.nodes['client-dev'], routes=set(), dev='wg0')), \
                patch.object(tunnel, 'run', return_value='[{"dst":"10.250.40.20"},{"dst":"10.250.40.33"}]'):
            self.assertEqual(tunnel.route_delta({'10.250.40.20/32'}), (set(), {'10.250.40.20/32'}))

    def test_disabled_then_enabled(self):
        self.dev['enabled'] = False
        self.build()
        self.assertNotIn('client-dev', self.hosts)
        self.assertEqual(len(self.nodes['gateway']['peers']), 1)
        self.assertFalse(self.vars['vpn_links'])
        tunnel.protect_peers('# managed-peer: client-dev\nPublicKey = prior', {}, {}, [], self.vars['disabled_clients'])
        self.dev['enabled'] = True
        self.build()
        self.assertEqual(len(self.nodes['gateway']['peers']), 2)

    def test_focus_retains_absent_peer(self):
        self.build('client-dev')
        self.assertNotIn('client-admin', self.hosts)
        self.assertEqual(len(self.nodes['gateway']['peers']), 2)

    def test_new_listener_and_revocation(self):
        self.data['services']['web']['ports'].append(8080)
        rule = self.data['policies'][0]
        rule['ports'].append(8080)
        self.build()
        self.assertIn('tcp dport 8080 ct direction original', self.firewall)
        rule['enabled'] = False
        self.build()
        self.assertNotIn('tcp dport 8080 ct direction original', self.firewall)
        self.assertFalse(self.nodes['client-dev']['services'])

    def test_empty_set(self):
        for c in self.data['clients'].values():
            c['groups'] = []
        self.build()
        self.assertEqual(self.vars['vpn_sets']['web_users'], [])
        self.assertIn('ip saddr @web_users', self.firewall)

    def test_subnet_and_ranges(self):
        self.data['policies'][0].update(subnet=True, protocol='udp', ports=['9000-9010'])
        self.build()
        self.assertEqual(self.nodes['client-admin']['services'], ['10.250.40.0/24'])
        self.assertIn('udp sport 9000-9010', self.firewall)

    def test_reject_unsafe_values(self):
        for field, value in [('ports', [65536]), ('ports', ['90-20']), ('protocol', 'all'),
                             ('group', 'unknown'), ('destination', 'missing'), ('name', 'web;drop'),
                             ('name', 'admin-ping'), ('subnet', 'yes')]:
            data = fixture()
            data['policies'][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                lab.compile_lab(data)

    def test_invalid_networks_and_clients(self):
        for ip in ['0.0.0.0', '172.16.30.255', '172.16.30.6', '172.16.30.1', '10.250.40.22']:
            self.dev['vpn'] = ip
            self.assertRaises(ValueError, lab.compile_lab, self.data)
        data = fixture()
        data['networks']['vpn']['cidr'] = '10.250.20.0/24'
        self.assertRaises(ValueError, lab.compile_lab, data)
