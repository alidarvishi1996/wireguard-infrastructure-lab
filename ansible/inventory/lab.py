#!/usr/bin/env python3
"""Compile public lab data into Vagrant machines, Ansible variables and test cases."""
import json
import os
import re
import sys
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        check(len(result) == len(node.value), f'duplicate key near line {node.start_mark.line + 1}')
        return result


def check(ok, field):
    if not ok:
        raise ValueError(f'Invalid or conflicting {field}')


def load():
    return yaml.load((ROOT / 'lab.yml').read_text(), Loader=UniqueLoader)


def identifier(name):
    check(isinstance(name, str) and re.fullmatch('[a-z][a-z0-9_-]{0,40}', name), f'identifier {name}')


def port(value):
    return type(value) is int and 1 <= value <= 65535


def ranges(items, field):
    check(isinstance(items, list) and items, field)
    result = []
    for item in items:
        check(port(item) or (isinstance(item, str) and re.fullmatch('[1-9][0-9]*-[1-9][0-9]*', item)), field)
        a, b = map(int, (str(item).split('-') * 2)[:2])
        check(port(a) and port(b) and a <= b and all(b < x or a > y for x, y in result), field)
        result.append((a, b))
    return sorted(result)


def compile_lab(data, focus=''):
    check(set(data) == {'networks', 'clients', 'wireguard', 'access_groups', 'services',
                        'policies', 'peer_policies', 'future_backend'}, 'top-level keys')
    networks, clients, services = (data[k] for k in ('networks', 'clients', 'services'))
    for section in ('peer_policies', 'policies'):
        check(isinstance(data[section], list), section)
    wg = data['wireguard']
    check(set(wg) == {'port','keepalive','revoked_keys'}, 'wireguard fields')
    check(port(wg['port']) and port(wg['keepalive']), 'WireGuard port or keepalive')
    check(isinstance(wg['revoked_keys'], list) and all(re.fullmatch('[A-Za-z0-9+/]{43}=', k)
          for k in wg['revoked_keys']), 'revoked_keys')
    nets, used, bridges = {}, set(), set()
    management = IPv4Network('192.168.121.0/24')

    def address(key, value):
        ip = IPv4Address(value)
        check(str(ip) == value and ip in nets[key] and ip not in (nets[key].network_address, nets[key].broadcast_address) and value not in used, f'{key} address {value}')
        used.add(value)

    for name, cfg in networks.items():
        identifier(name)
        fields = {'cidr','bridge','gateway','device'}
        if name == 'home':
            fields = {'cidr','bridge','router'}
        elif name == 'vpn':
            fields.remove('bridge')
        elif name == 'wan':
            fields.add('router')
        check(set(cfg) == fields, f'{name}.network fields')
        net = IPv4Network(cfg['cidr'])
        check(str(net) == cfg['cidr'] and any(net.subnet_of(IPv4Network(r)) for r in
              ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')) and 16 <= net.prefixlen <= 30
              and not any(net.overlaps(other) for other in [management, *nets.values()]), f'{name}.cidr')
        nets[name] = net
        if name != 'vpn':
            bridge = cfg['bridge']
            check(re.fullmatch('wglab-[a-z0-9-]+', bridge) and bridge not in bridges, f'{name}.bridge')
            bridges.add(bridge)
        for key in ('gateway', 'router'):
            if key in cfg:
                address(name, cfg[key])
    home, wan, vpn = (networks[k] for k in ('home', 'wan', 'vpn'))
    private = sorted(set(nets) - {'home', 'wan', 'vpn'}, key=lambda n: int(networks[n]['device'][3:]))
    for index, name in enumerate(['wan', *private], 6):
        check(networks[name]['device'] == f'ens{index}', f'{name}.device or NIC order')
    check(re.fullmatch('wg[0-9]{1,12}', vpn['device']), 'vpn.device')
    groups = data['access_groups']
    check(isinstance(groups, list) and len(set(groups)) == len(groups), 'access_groups')
    members = {}
    for group in sorted(groups):
        check(re.fullmatch('[a-z][a-z0-9_]{0,30}', group) and group not in
              'table ip set chain filter forward input output drop accept counter tcp udp icmp type elements'.split(),
              f'group {group}')
        members[group] = []
    machines = {}

    def machine(host, links, cpu=1, ram=1024):
        check(host not in machines, f'duplicate machine {host}')
        machines[host] = dict(cpus=cpu, memory=ram, interfaces=[
            dict(network=networks[k]['bridge'], ip=ip, prefix=nets[k].prefixlen) for k, ip in links])

    active = {}
    for host, c in sorted(clients.items()):
        check(re.fullmatch('client-[a-z0-9-]{1,40}', host), f'client {host}')
        check(set(c) == {'enabled','home','vpn','groups'}, f'{host}.fields')
        address('home', c['home'])
        address('vpn', c['vpn'])
        check(type(c['enabled']) is bool and isinstance(c['groups'], list)
              and len(set(c['groups'])) == len(c['groups']) and set(c['groups']) <= set(groups), f'{host}.enabled/groups')
        machine(host, [('home', c['home'])])
        if c['enabled']:
            active[host] = c
            for group in set(c['groups']):
                members[group].append(c['vpn'])
    check(not focus or focus == 'gateway' or focus in active, 'onboarding client')
    machine('router', [('home', home['router']), ('wan', wan['router'])], ram=768)
    machine('gateway', [(k, networks[k]['gateway']) for k in ['wan', *private]], 2, 1536)
    servers = {}
    for name, svc in sorted(services.items()):
        identifier(name)
        check(set(svc) == {'enabled','host','network','address','type','ports'}, f'{name}.service fields')
        host, net = svc['host'], svc['network']
        check(re.fullmatch('frontier|web-[a-z0-9-]+', host) and net in private and
              svc['type'] == 'nginx' and type(svc['enabled']) is bool, f'{name}.host/network/type')
        address(net, svc['address'])
        check(isinstance(svc['ports'], list) and svc['ports'] and all(port(p) and p != 22 for p in svc['ports'])
              and len(set(svc['ports'])) == len(svc['ports']), f'{name}.ports')
        machine(host, [(net, svc['address'])], 2, 1536)
        servers[host] = dict(svc, name=name)
    check('frontier' in servers, 'frontier definition')
    address('private_backend', data['future_backend'])
    machine('backend', [('private_backend', data['future_backend'])], 2, 1536)

    names, pairs, rules = set(), [], []
    destinations = {h: set() for h in active}
    permitted = {h: set() for h in active}
    for section in ('peer_policies', 'policies'):
        for rule in sorted(data[section], key=lambda r: r['name']):
            name = rule['name']
            identifier(name)
            check(name not in names and type(rule['enabled']) is bool, f'{name}.name/enabled')
            names.add(name)
            if section == 'peer_policies':
                check(set(rule) == {'name','enabled','clients'}, f'{name}.peer fields')
                a, b = rule['clients']
                check(a != b and a in clients and b in clients, f'{name}.clients')
                if rule['enabled'] and a in active and b in active:
                    for src, dst in ((a, b), (b, a)):
                        check((src, dst) not in pairs, f'duplicate peer policy {name}')
                        pairs.append((src, dst))
                continue
            group, target, proto = rule['group'], rule['destination'], rule['protocol']
            check(group in groups and target in services, f'{name}.group/destination')
            svc = services[target]
            check(not rule['enabled'] or svc['enabled'], f'{name} disabled service')
            check(proto in ('tcp', 'udp', 'icmp'), f'{name}.protocol')
            check(set(rule) <= {'name','enabled','group','destination','protocol','subnet',
                                'types' if proto == 'icmp' else 'ports'}, f'{name}.fields')
            check(type(rule.get('subnet', False)) is bool, f'{name}.subnet')
            if proto == 'icmp':
                check(rule['types'] == ['echo-request'], f'{name}.types')
                spans = [(0, 0)]
            else:
                spans = ranges(rule['ports'], f'{name}.ports')
            if not rule['enabled']:
                continue
            dest = str(nets[svc['network']]) if rule.get('subnet') else svc['address'] + '/32'
            for lo, hi in spans:
                rules.append(dict(name=name, group=group, protocol=proto, address=svc['address'],
                                  device=networks[svc['network']]['device'],
                                  port=str(lo) if lo == hi else f'{lo}-{hi}'))
                for host, c in active.items():
                    if group in c['groups']:
                        destinations[host].add(dest)
                        for p in [0, 22, *svc['ports']]:
                            if lo <= p <= hi:
                                permitted[host].add((target, proto, p))
    tests, nodes, denials = {}, {}, []
    for h, c in active.items():
        tests[h] = []
        for name, svc in sorted(services.items()):
            if not svc['enabled']:
                continue
            for proto, p in [('icmp', 0), ('tcp', 22), *[('tcp', p) for p in sorted(svc['ports'])]]:
                allow = (name, proto, p) in permitted[h]
                label = f'deny {h} {name} {proto} {p}'
                if not allow:
                    denials.append(dict(src=c['vpn'], device=networks[svc['network']]['device'],
                                         address=svc['address'], label=label,
                                         match='icmp type echo-request' if not p else f'tcp dport {p}'))
                tests[h].append(dict(service=name, address=svc['address'], host=svc['host'], port=p,
                                     protocol=proto, allow=allow, label=label))
        prefixes = sorted(destinations[h])
        prefixes = [v for v in prefixes if not any(v != other and IPv4Network(v).subnet_of(IPv4Network(other))
                                                  for other in prefixes)]
        nodes[h] = dict(address=c['vpn'] + '/32', enabled=True, shared=False, gateway=False,
                        interface=vpn['device'], port=None, keepalive=wg['keepalive'],
                        partners=sorted(dst for src, dst in pairs if src == h), services=prefixes)
    nodes['gateway'] = dict(address=f"{vpn['gateway']}/{nets['vpn'].prefixlen}", enabled=True,
                            shared=False, gateway=True, interface=vpn['device'], port=wg['port'],
                            keepalive=wg['keepalive'])
    selected = [] if focus == 'gateway' else [focus] if focus else list(active)
    inventory_groups = dict(clients=selected, routers=['router'], gateways=['gateway'], web_servers=list(servers),
                            wireguard_clients=selected, wireguard_gateways=['gateway'])
    lab = selected + ['router', 'gateway', *servers]
    shared = dict(lab_hosts=lab, lab_home=home['cidr'], lab_wan=wan['cidr'], router_lan=home['router'],
                  router_wan=wan['router'], gateway_wan=wan['gateway'], nat_enabled=False,
                  wireguard_network=vpn['cidr'], wireguard_interface=vpn['device'], wireguard_revoked_keys=wg['revoked_keys'],
                  wireguard_endpoint_ip=wan['gateway'], wireguard_nat_ip=wan['router'], wireguard_underlay_device='ens6',
                  wireguard_next_hop=home['router'], wireguard_management_device='ens5', wg_nodes=nodes,
                  vpn_denials=denials, vpn_sets=members, vpn_ruleset=rules, vpn_links=[dict(src=active[a]['vpn'], dst=active[b]['vpn'])
                  for a,b in sorted(pairs)], private_prefixes=[str(nets[k]) for k in private],
                  disabled_clients=sorted(set(clients)-set(active)), focused=bool(focus))
    variables = {}
    for h in lab:
        links = [dict(name=f'ens{i}', network=l['network'], addresses=[f"{l['ip']}/{l['prefix']}"],
                      dhcp4=False, dhcp6=False) for i,l in enumerate(machines[h]['interfaces'],6)]
        v = dict(network_interfaces=links, expected_links=[l['network'] for l in links], probe_targets=[])
        if h in nodes:
            v.update(wireguard_enabled=True, wireguard_address=nodes[h]['address'])
        if h in active:
            links[0]['routes'] = [dict(to=wan['cidr'], via=home['router'])]
            v['access_tests'] = tests[h]
            v['probe_targets'] = [dict(ip=home['router'], dev='ens6'),
                                  dict(ip=wan['gateway'], dev='ens6', via=home['router'])] + [
                                      dict(ip=active[n]['home'], dev='ens6') for n in selected if n != h]
        elif h == 'gateway':
            v.update(wireguard_listen_port=wg['port'], probe_targets=[dict(ip=wan['router'], dev='ens6')])
        elif h == 'router':
            v.update(nat_enabled=True, nat_table='lab_nat', nat_source=home['cidr'], nat_destination=wan['cidr'],
                     nat_interface='ens7', probe_targets=[dict(ip=active[n]['home'], dev='ens6') for n in selected]
                     + [dict(ip=wan['gateway'], dev='ens7')])
        else:
            svc = servers[h]
            hop = networks[svc['network']]['gateway']
            links[0]['routes'] = [dict(to=vpn['cidr'], via=hop)]
            v.update(web=svc, return_hop=hop, probe_targets=[dict(ip=hop, dev='ens6')])
        variables[h] = v
    shared['wg_active'] = selected + ['gateway']
    inventory = {key: dict(hosts=hosts) for key, hosts in inventory_groups.items()}
    inventory.update(lab=dict(children=['clients','routers','gateways','web_servers','wireguard_nodes'], vars=shared),
                     wireguard_nodes=dict(children=['wireguard_clients','wireguard_gateways']),
                     _meta=dict(hostvars=variables))
    return inventory, machines


if __name__ == '__main__':
    try:
        inv, machines = compile_lab(load(), os.getenv('LAB_FOCUS', ''))
        arg = sys.argv[1]
        if arg == '--hosts':
            print(*inv['lab']['vars']['lab_hosts'], sep='\n')
        elif arg == '--machines':
            print(json.dumps(machines))
        elif arg == '--validate':
            print('PASS  Topology and policy validation')
        elif arg == '--list':
            print(json.dumps(inv))
        else:
            print('{}')
    except (ValueError, KeyError, TypeError, AttributeError, yaml.YAMLError) as exc:
        sys.exit(f'lab.yml: {exc}')
