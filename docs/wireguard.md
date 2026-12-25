# WireGuard over a simulated home NAT

The tunnel terminates on the gateway. Policy grants selected private service routes. The home router forwards the outer packets and applies its existing masquerade rule. Clients have forwarding disabled. The gateway routes approved pairs according to the [multi-peer policy](wireguard-multiple-peers.md). Management DHCP, DNS and default routes stay unchanged.

| Guest | Interface | Tunnel address | Peer AllowedIPs | UDP behavior |
| --- | --- | --- | --- | --- |
| gateway | wg0 | 172.16.30.1/24 | One /32 per client | Listen on 41194 and learn the return endpoint |
| client-admin | wg0 | 172.16.30.6/32 | 172.16.30.1/32, 172.16.30.100/32, 10.250.40.20/32 | Dynamic source port, endpoint 10.250.20.10:41194, keepalive 25 s |
| client-dev | wg0 | 172.16.30.100/32 | 172.16.30.1/32, 172.16.30.6/32, 10.250.40.20/32 | Dynamic source port, same WAN endpoint, keepalive 25 s |

```mermaid
flowchart LR
  A["client-admin wg0<br/>172.16.30.6"] -. "Encrypted tunnel" .-> G["gateway wg0<br/>172.16.30.1"]
  A --> C["ens6 10.250.10.10"]
  C --> R["router LAN 10.250.10.1"]
  R --> N["SNAT 10.250.20.20"]
  N --> W["gateway ens6<br/>10.250.20.10 UDP 41194"]
  W --> G
```

## Two routing decisions

Linux chooses a device using its routing tables. On the client, wg-quick installs the host route for 172.16.30.1 through wg0. Netplan already routes 10.250.20.10 via 10.250.10.1 on ens6. Keeping the outer destination off the tunnel avoids recursion.

WireGuard then selects a peer by matching the inner destination against AllowedIPs. On reception the authenticated peer must also be authorized for the inner source. A connected /24 on the gateway does not authorize the entire subnet as a peer.

```mermaid
sequenceDiagram
  participant C as client-admin
  participant R as router
  participant G as gateway
  Note over C: Linux selects wg0 and AllowedIPs selects the gateway
  C->>R: Initiate handshake to WAN port 41194
  R->>G: Translate source to 10.250.20.20 and a mapped UDP port
  G-->>R: Authenticate peer and reply to learned endpoint
  R-->>C: Reverse the NAT mapping
  C->>R: Keepalive refreshes NAT when idle
  C->>G: Encrypted IP packet carrying ICMP to 172.16.30.1
  G-->>C: Encrypted echo reply
```

The handshake authenticates the configured peer identities and establishes session keys. Encrypted UDP packets conceal the inner IP packet. The outer IP addresses and UDP ports remain visible. Authenticated incoming traffic lets the gateway learn a changing client endpoint. The client sends persistent keepalives during idle periods to maintain the NAT mapping. Never copy the observed endpoint into the gateway file.

## Identity and adoption

The role installs wireguard-tools on both tunnel peers. The guest helper locks the root-owned directory `/etc/wireguard` (0700). It expects root-owned regular files with mode 0600.

| File | Lifecycle |
| --- | --- |
| `wg0_private.key` | Reuse an existing valid key. If absent, recover the single embedded private key from wg0.conf. Generate with wg genkey only for a new identity. |
| `wg0_public.key` | Derive with wg pubkey, create if missing, reject a mismatch. |
| `wg0.conf` | Assemble inside the guest using the local private key and the public peer template. |

An empty key, an orphaned public key, conflicting identities, symlinks, unsupported extra directives or a live interface without clear systemd ownership stop adoption. Existing files are never silently rotated. Do not delete keys to clear an error.

Ansible gathers only public identities and change flags. All peers finish key preparation before any configuration is built. All candidate plans must succeed before the gateway is applied. The client follows in a separate task. An unavailable peer or a partial inventory stops the run. Avoid limits, serial batches, skipped preflight, and task-level restarts. Use the complete wireguard tag for selective deployment.

Recreating a guest without persistent state creates a new identity. Refresh SSH and run the complete workflow so the surviving peer receives its replacement public key. Ordinary reruns and guest reboots retain keys.

## Configuration and service lifecycle

The guest strips wg-quick directives and passes the resulting configuration to wg setconf on a disposable device in a temporary network namespace. The guest needs util-linux unshare, iproute2 and kernel WireGuard support. The module may load on demand. A planning check uses transient resources only during a real deployment.

wg manages WireGuard peers and cryptographic parameters. wg-quick adds Linux addresses and routes and runs through wg-quick@wg0.service. The helper atomically replaces a changed file, uses wg syncconf for peer changes, reconciles client host routes independently, and restarts the unit when link changes require it. It compares configured values, ignores dynamic gateway endpoints and counters, and avoids restarting a healthy tunnel. SaveConfig is never enabled.

## Deployment

For a fresh lab, follow the [quick start](../README.md#quick-start), install the collection dependencies, and run `make configure` and `make verify` from the repository root. Make refreshes SSH before each target. For an existing working underlay use the commands below.

```bash
make wireguard-check
make wireguard
make wireguard-verify
make wireguard
```

The equivalent direct commands run from the Ansible directory.

```bash
cd ansible
./scripts/generate-ssh-config.sh
ansible-playbook playbooks/wireguard.yml --check --diff
ansible-playbook playbooks/wireguard.yml
ansible-playbook playbooks/verify-wireguard.yml
ansible-playbook playbooks/wireguard.yml
```

Check mode validates the public topology and package plan. The standalone play also checks the existing WAN path. A fresh full dry run cannot exercise routes that have yet to be installed. No keys are generated and no activation is simulated. Sensitive tasks suppress output and diffs.

## Verification and persistence

The client sends the first tunnel ping. The gateway replies through the learned mapping and then initiates a reverse ping. The verifier checks the administrative UP flag even when the operational state is UNKNOWN. It checks package, systemd enablement and activity, addresses, selected routes, peer keys, allowed prefixes, keepalive, endpoints, recent handshakes, positive RX and TX counts, and SSH. The translated source must be 10.250.20.20 with a valid variable port. Probes update transient network state without changing configuration.

Expect zero changes on verification and on the second deployment with a current package cache. Compare public identities and service start timestamps before and after the second run. For an optional persistence test, manually reboot one guest at a time during a maintenance window, wait for SSH, and run `make wireguard-verify` after each reboot **before** applying configuration again. Confirm the same public identity and a fresh handshake.

To exercise provisioning from scratch without deleting the working lab, use a separate isolated Libvirt environment with no overlapping lab networks. Clone the tracked repository without .vagrant, ssh_config or guest keys and follow the fresh deployment steps. Never run two copies with the same addresses on shared networks.

## Diagnosis and recovery

Run the following inside a tunnel guest with appropriate guest privileges. Review logs privately before sharing anything. Avoid wg showconf, wg dump output and printing configuration files.

```bash
ip -br addr
ip route
wg show wg0 public-key
wg show wg0 endpoints
wg show wg0 latest-handshakes
wg show wg0 transfer
systemctl status wg-quick@wg0
journalctl -u wg-quick@wg0 -b
```

On client-admin compare the inner and outer paths. Capture on wg0 to see ICMP and on ens6 to see encrypted UDP.

```bash
ip route get 172.16.30.1
ip route get 10.250.20.10
ping -I wg0 -c 3 172.16.30.1
tcpdump -pni wg0 icmp
tcpdump -pni ens6 udp port 41194
```

On the gateway check `ss -ulnp` and `tcpdump -pni ens6 udp port 41194`. On the router inspect `conntrack -L -p udp --dport 41194` and `nft list ruleset`. If UDP arrives without a handshake, compare only public identities and confirm the listener port. If the handshake succeeds but ping fails, check both AllowedIPs lists and Linux routes. Keep the gateway free of dedicated home return routes.

For an unmanaged interface, establish who owns it and compare its public identity and addressing with the intended peer before any manual handover. Preserve a protected guest-local backup before changing manual files. Resolve identity conflicts from a trusted copy on that same guest. Never send private material to the controller.

An activation failure triggers a per-guest attempt to restore the previous file and service state. This cannot undo an interruption, a later end-to-end failure, or a successful change on another peer. Inspect both units, recover the affected guest's known-good configuration locally if needed, restore the intended inventory and rerun the complete peer group. A censored task failure is expected for protected operations.

## Peer management

See [Multi-peer WireGuard](wireguard-multiple-peers.md) for onboarding and revocation. Consult the [role inputs](../ansible/roles/wireguard/README.md), [WireGuard Quick Start](https://www.wireguard.com/quickstart/) and [wg manual](https://man7.org/linux/man-pages/man8/wg.8.html).

Authenticated packets can update a peer endpoint after roaming. The public key remains the identity. [Documentation index](README.md)
