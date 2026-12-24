# WireGuard Infrastructure Lab

Build and verify a routed IPv4 network on four Ubuntu guests. Two clients share a home network, a router translates their source addresses, and a gateway receives traffic on a simulated WAN. Both clients connect to the gateway and can exchange routed traffic over WireGuard. See [Multi-peer deployment](docs/wireguard-multiple-peers.md) for admission, forwarding policy and revocation. See the [WireGuard guide](docs/wireguard.md) for migration, validation and recovery.

## Quick start

With prerequisites installed, run `make deploy` in the repository root to start the inventory hosts, configure them and verify the lab. For an existing manual installation, first review the [adoption and removal rules](docs/wireguard-multiple-peers.md). Run `make test` for offline tests with Python 3, PyYAML and Jinja2.

## Start with a running lab

Run `vagrant status` in the project root. If `client-admin`, `client-dev`, `router`, and `gateway` are running, proceed directly to the checks below. Leave `frontier` and `backend` uncreated.

Run all Ansible commands from `ansible/`. The SSH configuration path is relative to that directory.

```bash
cd ansible
ansible-galaxy collection install -r requirements.yml
./scripts/generate-ssh-config.sh
ansible-inventory --graph
ansible lab -m ansible.builtin.ping
ansible-playbook playbooks/preflight.yml
```

If `ansible.posix` is installed and the generated SSH file is current, skip the installation and generation steps. Refresh the file after a DHCP address or key change. Stop on any error.

| Check | Expected result |
| --- | --- |
| SSH configuration | The helper writes `ssh_config` with mode `0600` |
| Inventory | Four hosts under `lab`, grouped into `clients`, `routers`, and `gateways` |
| Ansible ping | Each guest returns `pong` over SSH |
| Preflight | Every guest reports `changed=0`, `unreachable=0`, and `failed=0` |

### Preview, apply, and verify

Preview the proposed changes, including any migration of manual configuration.

```bash
ansible-playbook playbooks/site.yml --check --diff
```

Review the diff before continuing. On a fresh guest, checks that depend on the nftables package may be deferred until installation. See [Testing](docs/testing.md) for a host comparison procedure.

```bash
ansible-playbook playbooks/site.yml
ansible-playbook playbooks/verify.yml
ansible-playbook playbooks/site.yml
```

The first run may change guest files and runtime state. Verification checks the actual packet path and source translation. The final run checks idempotency. Expect zero changes on unchanged guests while the APT cache is current.

### Run one phase at a time

For a guided first deployment, use these four playbooks in place of the first full apply. Each starts with the same four-host preflight.

| Command | Scope |
| --- | --- |
| `ansible-playbook playbooks/common.yml` | Install [diagnostic tools](ansible/roles/common/README.md) and handle guest sudo compatibility |
| `ansible-playbook playbooks/network.yml` | Stage and activate [Netplan](ansible/roles/netplan/README.md) addresses and routes |
| `ansible-playbook playbooks/router.yml` | Configure [forwarding](ansible/roles/ip_forwarding/README.md) and [source NAT](ansible/roles/nftables/README.md), and check forwarding on the other guests |
| `ansible-playbook playbooks/wireguard.yml` | Configure and test WireGuard on the gateway and enabled clients |

Follow with `verify.yml` and a full `site.yml` run. To select a role, use a tag such as `ansible-playbook playbooks/site.yml --tags network`. Available tags are `common`, `network`, `forwarding`, `nftables`, `router`, and `wireguard`. The router tag selects both router roles. Keep all four hosts in scope and retain the `always` checks.

## Provision a new lab

The reference environment uses Ubuntu 26.04 LTS on amd64, KVM, system Libvirt, Vagrant 2.4.9, vagrant-libvirt 0.12.2, and the `cloudsoe/ubuntu-26.04` box at version `202611.15.0`.

The controller needs Bash, Python 3, OpenSSH, Ansible, and read access to `qemu:///system` through `virsh`. Guests need Python 3, Netplan with systemd-networkd, passwordless sudo for `vagrant`, and package repository access over management DHCP.

Only when provisioning is required, run this command from the project root and then follow the startup checks above.

```bash
vagrant up client-admin client-dev router gateway --provider=libvirt
```

Avoid an unqualified `vagrant up`, which also selects the two future guests.

## Network design

```mermaid
flowchart LR
  H[Ansible controller] --> M[vagrant-libvirt DHCP]
  M -. ens5 .-> A[client-admin]
  M -. ens5 .-> D[client-dev]
  M -. ens5 .-> R[router]
  M -. ens5 .-> G[gateway]
  A --- L[wglab-home]
  D --- L
  L --- R
  R --- W[wglab-wan]
  W --- G
  G --- P[wglab-private1]
  G --- Q[wglab-private2]
```

All physical lab interface addresses use a /24 prefix. Each guest keeps its DHCP lease and default route on `ens5`.

| Guest | ens6 | ens7 | ens8 |
| --- | --- | --- | --- |
| client-admin | 10.250.10.10 | — | — |
| client-dev | 10.250.10.20 | — | — |
| router | 10.250.10.1 | 10.250.20.20 | — |
| gateway | 10.250.20.10 | 10.250.40.10 | 10.250.50.10 |

Both clients route `10.250.20.0/24` through `10.250.10.1`. The router masquerades matching traffic on `ens7`. The gateway can reply to its directly connected neighbor without a dedicated route to the home network.

```mermaid
sequenceDiagram
  participant A as client-admin
  participant R as router
  participant G as gateway
  A->>R: 10.250.10.10 to 10.250.20.10
  R->>G: 10.250.20.20 to 10.250.20.10
  G->>R: 10.250.20.10 to 10.250.20.20
  R->>A: 10.250.20.10 to 10.250.10.10
```

## Project guide

| Path | Responsibility |
| --- | --- |
| `Vagrantfile` | VM resources and Libvirt network attachments |
| `ansible/ansible.cfg` and `requirements.yml` | Inventory path, role lookup, SSH options, and collection dependencies |
| `ansible/inventory/` | Host groups, shared variables, per-guest interfaces, routes, and test targets |
| `ansible/scripts/` | SSH configuration generation and read-only domain inspection |
| `ansible/playbooks/` and `ansible/roles/` | Execution order, guest configuration, and verification |

Read [Architecture](docs/architecture.md) for identity checks and expansion, [Networking](docs/networking.md) for the packet walkthrough, [Testing](docs/testing.md) for reproducible checks, and [Troubleshooting](docs/troubleshooting.md) for recovery procedures.

## WireGuard on an existing lab

From the repository root, run `make wireguard-check`, then `make wireguard` and `make wireguard-verify`. Each target refreshes the generated SSH aliases. Review the [key adoption rules](docs/wireguard.md#identity-and-adoption) before the first deployment.

Use `make base` for the original infrastructure and `make configure` for the entire lab. Run `make verify` for the complete test suite. For base verification alone run `cd ansible && ansible-playbook playbooks/verify.yml --skip-tags wireguard`. The full workflow requires all four running guests, including the NAT router.
