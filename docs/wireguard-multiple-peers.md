# Multi-peer WireGuard

## Packet paths

```mermaid
flowchart LR
  A["client-admin<br/>10.250.30.6"] -->|UDP| R["Home NAT<br/>10.250.20.20"]
  D["client-dev<br/>10.250.30.100"] -->|UDP| R
  R -->|distinct translated ports| G["gateway<br/>10.250.20.10 UDP 41194"]
  A -. "inner source .6" .-> H["gateway wg0<br/>10.250.30.1"]
  H -. "inner source .6" .-> D
```

Each client has one gateway peer. The gateway maps each public key to a single host prefix. Both peers share the translated IP but have independent UDP endpoint tuples. The gateway learns those tuples from authenticated packets. Neither port belongs in inventory.

| Node | Local address | AllowedIPs |
| --- | --- | --- |
| gateway | 10.250.30.1/24 | admin 10.250.30.6/32 and dev 10.250.30.100/32 on separate peers |
| client-admin | 10.250.30.6/32 | 10.250.30.1/32, 10.250.30.100/32 |
| client-dev | 10.250.30.100/32 | 10.250.30.1/32, 10.250.30.6/32 |

For an admin request, the gateway authenticates the incoming source, decrypts the packet, routes it from wg0 back to wg0, checks the forward chain and encrypts it for dev. Dev receives the original 10.250.30.6 source and returns traffic via its gateway peer. The outer UDP packets traverse home NAT. The inner packets need no translation because each side has a return route.

## Admission and forwarding

The clients inventory group describes physical home guests. Only explicitly listed wireguard_clients with wireguard_enabled true participate. The group supplies the enabled default. The router is excluded. Client membership is sorted by hostname. Each client receives the gateway /32 first, followed by every other client for which both ends opt into wireguard_allow_inter_peer. This is a shared group of mutually reachable peers. Leave the option unset for gateway-only access.

The gateway enforces this policy independently of client routes. The dedicated ip lab_vpn table has a drop policy on IPv4 forwarding and exact rules for each allowed source and destination on wg0. It also blocks transit between all physical interfaces. Local input and output, SSH and the UDP listener remain outside the forward chain. There is no VPN NAT. Reserve this table for the role. The gateway is dedicated to this lab.

Ansible validates and loads the replacement table as one nft transaction before setting ip_forward. The lab-vpn-forward service runs after systemd-sysctl and nftables and before wg-quick at boot. It loads the filter first and only then applies /etc/wireguard/lab-forwarding.conf. Do not independently enable gateway forwarding in other boot files. Do not flush the ruleset or restart the global nftables service. If earlier manual forwarding is still active, the filter takes effect during deployment after candidate validation.

## Deployment and adoption

From the repository root with the [prerequisites](../README.md#provision-a-new-lab) installed, use the following sequence for the existing lab.

```bash
make test
make inventory
make ping
make wireguard-check
make wireguard
make wireguard-verify
make verify
make wireguard
```

For a complete initial deployment run `make deploy`. For a full idempotency check repeat `make configure` with a current APT cache. Expect zero changes, failures and unreachable hosts on an unchanged lab. Make refreshes SSH before contacting guests. Check mode validates inventory and the package plan without generating keys, testing live changes or authorizing removal.

All lab members must pass preflight. Never use --limit, --start-at-task or skip preflight. The role derives public keys on each guest, checks for duplicates, and plans every candidate before activation. A missing public file can be rebuilt from the local private key. Manual identities must agree with the live interface and wg-quick file. Inspect [identity adoption](wireguard.md#identity-and-adoption) for ownership and permission requirements.

A running gateway uses wg syncconf for peer changes. Its connected /24 already covers clients. On clients, syncconf changes WireGuard permissions while ip route adds missing /32 routes and removes obsolete direct routes from the previous wg0 AllowedIPs within the overlay. The persistent file lets wg-quick reconstruct them at startup. Existing links with incorrect addressing or state may require restart. Activation recovery is per guest. Recheck all peers after any partial failure.

## Add client-sre

This example is intentionally absent from the deployed inventory. Add this entry to the machines hash in Vagrantfile before the router entry.

```ruby
"client-sre" => {
  cpus: 1, memory: 1024, interfaces: { home: "10.250.10.30" }
},
```

In ansible/inventory/hosts.yml add client-sre under clients.hosts and wireguard_nodes.children.wireguard_clients.hosts within lab.children. Create ansible/inventory/host_vars/client-sre.yml with the following content.

```yaml
network_interfaces:
  - name: ens6
    network: wglab-home
    addresses: [10.250.10.30/24]
    dhcp4: false
    dhcp6: false
    routes:
      - to: "{{ lab_wan }}"
        via: "{{ router_lan }}"
probe_targets:
  - ip: "{{ router_lan }}"
    dev: ens6
  - ip: "{{ gateway_wan }}"
    dev: ens6
    via: "{{ router_lan }}"
wireguard_address: 10.250.30.101/32
wireguard_allow_inter_peer: false
```

Run `make inventory` and `make onboard CLIENT=client-sre`. The name validates the request. The workflow provisions active inventory guests and reconciles the entire group. The new client can reach 10.250.30.1. Its public identity and the gateway configuration require no manual editing. The SSH helper uses the same inventory selection as make up.

## Revoke a peer deliberately

1. On the gateway, inspect `wg show wg0 allowed-ips` and identify the public key for the exact retiring /32. Record only the public key.
2. Set `wireguard_enabled: false` in the retiring client's host_vars. Keep its VM reachable during reconciliation. For a permanently removed guest, remove it from both inventory groups and update any base probe targets referencing it.
3. Replace the empty wireguard_revoked_keys list in ansible/inventory/group_vars/wireguard_nodes.yml with a YAML list containing the quoted public key. An unexplained key in either the file or runtime blocks deployment. An unavailable machine never counts as consent.
4. Run `make wireguard-check`, `make wireguard` and `make wireguard-verify`. Confirm the old key is absent with `wg show wg0 peers` on the gateway. Inspect the remaining clients with `ip route show dev wg0`. Remove the temporary revocation entry after convergence.
5. The disabled guest retains its local service files and private key. Its old key has no gateway access. At least one active client must remain. Revocation does not remove a machine from the physical network.

## Persistence tests

After a verified deployment, run each disruptive test manually during a maintenance window. Wait for SSH and verify before any corrective configuration.

```bash
for host in client-admin client-dev gateway router; do
  vagrant reload "$host" && make wireguard-verify || break
done
vagrant halt client-dev
vagrant up client-dev --provider=libvirt
make wireguard-verify
make verify
```

For a guest-only reboot use `vagrant ssh gateway -c 'sudo systemctl reboot'`, wait for the guest to return, then run `make wireguard-verify`. A dropped SSH session during reboot is expected.

## Recreate disposable guests

Destruction permanently loses local keys and guest data. First complete a successful adoption run so the managed-peer comments identify replacement keys for an unchanged hostname. On a disposable lab, to replace only client-dev run the following interactive commands.

```bash
vagrant destroy client-dev
make onboard CLIENT=client-dev
```

For a clean four-guest rebuild after backing up any needed data, use the following sequence. Confirm only the listed machines. A separate isolated Libvirt environment is preferable when the original lab must be retained.

```bash
vagrant destroy client-admin client-dev gateway router
make deploy
make configure
```

## Diagnosis

On clients run `ip route get 10.250.20.10` and check for ens6 via 10.250.10.1. On admin, `ip route get 10.250.30.100` must select wg0. On dev observe `tcpdump -pni wg0 icmp` while admin runs `ping -I wg0 -c 3 10.250.30.100`. The source must be 10.250.30.6.

On the gateway inspect `wg show wg0 endpoints`, `wg show wg0 latest-handshakes`, `nft -s list table ip lab_vpn`, `sysctl net.ipv4.ip_forward` and `journalctl -b -u lab-vpn-forward`. A censored planning failure can indicate an unmanaged public identity. Compare the public mapping with inventory before authorizing any removal. Never share private files or full configuration dumps.
