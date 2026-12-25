# Implementation review

[Documentation index](README.md) · [Migration and rebuild](automation.md) · [Operations](configuration.md) · [Acceptance tests](testing.md)

## Design decisions

A single public model drives both orchestration tools. This adds a Python and PyYAML dependency to Vagrant and keeps addresses, device order and policy references consistent. Credentials stay on guests. A persistent association between each managed name and public key allows focused operations after initial adoption. A total rebuild requires either restoring protected guest identities or adopting newly generated ones.

Routes select a tunnel. The gateway authorizes individual flows using the actual inner source, a named membership set, destination, interface pair, protocol and connection direction. Explicit reverse rules preserve revocation semantics. Separate router NAT and gateway forwarding keep the original inner source visible at the service. Kernel-normalized comparisons require guest network namespace support but avoid resetting counters during an unchanged run.

## Added files

Paths in each row share the indicated directory.

| Directory | File | Purpose |
| --- | --- | --- |
| Root | lab.yml | Public networks, hosts, WireGuard settings, services and grants |
| ansible/inventory | lab.py | Validate declarations and derive machines, inventory, routes, sets and expected probes |
| ansible/playbooks | services.yml | Select the web provisioning phase |
| ansible/playbooks | verify-web.yml | Run preflight before service checks |
| ansible/playbooks | access.yml | Correlate client results, gateway counters and server logs |
| ansible/roles/nftables/files | compare.py | Compare the guest policy with a disposable namespace |
| ansible/roles/web_server/tasks | main.yml | Manage the private Nginx site and boot order |
| ansible/roles/web_server/tasks | verify.yml | Check listeners, health, service and return route |
| ansible/roles/web_server/handlers | main.yml | Validate and reload changed configuration |
| ansible/roles/web_server/templates | index.html.j2 | Render the service landing page |
| ansible/roles/web_server/templates | lab.conf.j2 | Define listeners, access log and health endpoint |
| ansible/scripts | probe.py | Run device-bound probes and compare drop counters |
| ansible/scripts | docs.py | Generate and check desired-state tables |
| tests | test_policy.py | Exercise policy changes, rejection and lifecycle scenarios |
| tests/fixtures | policy.yml | Freeze regression inputs independently of operator changes |
| docs | README.md | Guide and diagram index |
| docs | automation.md | Workflow, migration and rebuild |
| docs | configuration.md | Policy and additional service examples |
| docs | desired-state.md | Generated inventory and expected access |
| docs | firewall.md | Stateful decision sequence and isolation |
| docs | implementation.md | Design rationale and file inventory |

## Updated files

| Directory | Files and responsibilities |
| --- | --- |
| Root | .gitignore excludes exports and transient output. Makefile exposes deployment and checks. Vagrantfile consumes generated definitions. README.md introduces topology and quick start. |
| ansible | ansible.cfg selects the dynamic source. inventory/group_vars/all.yml retains SSH defaults. |
| ansible/playbooks | preflight.yml guards selected guests and interfaces. site.yml integrates web provisioning. verify.yml combines dynamic underlay, tunnel and service verification. |
| ansible/roles | common/README.md documents actual package ownership. netplan/README.md covers service routing. ip_forwarding/tasks/gateway.yml persists IPv6 transit restrictions. |
| ansible/roles/nftables | README.md describes ownership. templates/vpn.nft.j2 renders sets and rules. tasks/vpn-state.yml compares them. tasks/vpn.yml validates and applies them. tasks/vpn-check.yml audits live and boot state. |
| ansible/roles/wireguard | README.md covers lifecycle. files/tunnel.py derives peers and reconciles routes. templates/wg.conf.j2 records managed peer names. |
| ansible/roles/wireguard/tasks | validate.yml builds the topology. exchange.yml combines public identities. configure.yml handles an empty client selection. main.yml installs capture tools and scopes checks. verify.yml probes active peers. |
| ansible/scripts | generate-ssh-config.sh uses the selected inventory. |
| tests | test_wireguard.py accounts for explicit peer permissions. |
| docs | architecture.md shows packet flow. networking.md explains paths. testing.md lists acceptance checks. troubleshooting.md covers diagnosis. wireguard.md explains sessions. wireguard-multiple-peers.md covers client changes. |

The old ansible/inventory/hosts.yml, group_vars/wireguard_nodes.yml and host_vars/{client-admin,client-dev,gateway,router}.yml under that inventory are superseded by the compiler. Its --hosts mode replaces ansible/scripts/lab-hosts.py.

## Acceptance boundary

Run the [testing sequence](testing.md) on the intended guests before treating these policies as deployed. A successful local render does not establish guest support for nftables, successful key adoption, source preservation, repeatability or boot persistence. Review manual Netplan entries and Nginx sites first. A full initial run requires every enabled client. Reconcile all clients after a focused update.
