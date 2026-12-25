# WireGuard Infrastructure Lab

**KVM / libvirt** · **Vagrant** · **Ansible** · **IPv4 split tunnel**

Build a private web network and trace a request from a VPN client to an Nginx access log. Change group membership in one [configuration file](lab.yml), then inspect the routes, peer permissions and firewall decisions it produces.

[Quick start](#quick-start) · [Architecture](docs/architecture.md) · [Access matrix](docs/desired-state.md) · [Documentation](docs/README.md)

## Architecture

```mermaid
flowchart TB
  subgraph Host["Physical workstation · Ansible and Vagrant"]
    M["Virtual management · 192.168.121.0/24 · ens5 DHCP"]
    subgraph KVM["KVM / libvirt guests"]
      A["client-admin · ens6 .10<br/>wg0 172.16.30.6"]
      D["client-dev · ens6 .20<br/>wg0 172.16.30.100"]
      H["Virtual home · 10.250.10.0/24"]
      R["router · ens6 .1 / ens7 .20<br/>IPv4 forwarding and outer SNAT"]
      W["Virtual WAN · 10.250.20.0/24"]
      G["gateway · ens6 .10 · UDP 41194<br/>wg0 .1 · forwarding and nftables"]
      V["WireGuard · 172.16.30.0/24<br/>Encrypted UDP over home and WAN"]
      P["Virtual web LAN · 10.250.40.0/24"]
      F["web-server · frontier<br/>ens6 .20 · Nginx TCP 80"]
      B["Virtual backend LAN · 10.250.50.0/24"]
      X["Future backend · .20"]
      A & D --> H --> R --> W --> G
      A & D -. encrypt .-> V -. decrypt .-> G
      G -->|ens7 .10| P --> F
      G ---|ens8 .10| B -. planned .-> X
    end
    M -. SSH only .-> A & D & R & G & F
  end
  classDef vpn fill:#103b53,color:#effaff,stroke:#39bad1
  classDef service fill:#12483e,color:#effff9,stroke:#48c9a0
  class V,G vpn
  class F,P service
```

The overlay arrows describe the same traffic carried by the underlay. The gateway decrypts requests before forwarding plain HTTP to the private LAN. Management provides SSH and package access. The future backend stays outside deployment.

| Component | Responsibility |
| --- | --- |
| Vagrant and libvirt | Stable VM identities, storage and isolated virtual links |
| Ansible and Netplan | Guest configuration, static addresses and return routes |
| WireGuard and systemd | Guest-local identities, live peer updates and boot persistence |
| nftables and conntrack | Outer masquerade and stateful group authorization |
| Nginx | Private listener, health endpoint and original source logs |

## Quick start

Reference environment: Ubuntu 26.04 amd64, KVM, system libvirt, Vagrant 2.4.9, vagrant-libvirt 0.12.2, box `cloudsoe/ubuntu-26.04` version `202611.15.0`. Use a regular account with Libvirt access, Bash, GNU Make, OpenSSH, Python 3.10+ with PyYAML and Jinja2, Ansible Core 2.16+ and the ansible.posix collection. Guests need Python 3, sudo, systemd-networkd, Netplan, repository access and a kernel supporting WireGuard, nftables and network namespaces.

Copy the SSH or HTTPS clone URL from this repository's Code menu. Using a shell variable keeps personal account identifiers out of the documentation.

```bash
read -r -p 'Repository clone URL: ' REPO_URL
git clone "$REPO_URL" wireguard-infrastructure-lab
cd wireguard-infrastructure-lab
ansible-galaxy collection install -r ansible/requirements.yml
make help
make validate
make test
make up
make provision
make verify
```

`make deploy` combines the last three operations. Existing installations should first review [migration](docs/automation.md#migration). Avoid bare `vagrant up`, which also selects future and disabled definitions.

## Start with a running lab

```bash
make status
make inventory
make ping
make wireguard-check
make provision
make verify
vagrant ssh client-admin -c 'curl --noproxy "*" --interface wg0 http://10.250.40.20/'
```

Expect the internal landing page. Use `make test-web` to correlate each permitted HTTP request with its VPN address in Nginx. Use `make provision` again to check convergence. See [testing](docs/testing.md) and [troubleshooting](docs/troubleshooting.md).

## Access model

| Source | Peer | HTTP 80 | ICMP echo to web | SSH 22 to web |
| --- | --- | --- | --- | --- |
| Admin | Dev allowed | Allow | Allow | Drop |
| Dev | Admin allowed | Allow | Drop | Drop |

The [generated inventory](docs/desired-state.md) lists all networks, VM addresses, listeners, groups and test expectations. Edit [lab.yml](lab.yml) to change permissions. Follow [configuration examples](docs/configuration.md), then run `make docs`, `make validate`, `make provision` and `make verify`. Gateway rules check both connection direction and current set membership. VPN clients receive specific host routes by default. Local key files stay inside the guest. IPv4 filtering does not protect IPv6. Read [security and firewall scope](docs/firewall.md).

## Explore the project

- `Vagrantfile` and `Makefile` orchestrate creation, configuration and checks.
- `ansible/inventory/lab.py` compiles the model. `ansible/playbooks/` coordinates protected phases. `ansible/roles/` contains guest tasks and templates.
- `tests/` exercises policy changes offline. `make lint` checks the repository and generated tables.
- [Eight diagrams and technical guides](docs/README.md) explain longest-prefix matching, cryptokey routing, NAT traversal, connection tracking and the distinction between reachability and authorization.

## Roadmap and license

The current scope includes a routed internal web service and group policies. Private DNS, a backend application and IPv6 policy remain future work. This repository has no license file. No license is implied.
