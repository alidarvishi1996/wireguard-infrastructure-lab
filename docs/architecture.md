# Architecture and ownership

Vagrant creates the guests and attaches their virtual NICs. The four lab networks use Libvirt's `veryisolated` mode with DHCP disabled. The Vagrantfile sets `auto_config: false`, so Ansible supplies the guest addresses and routes.

| Network | Prefix | Current attachments |
| --- | --- | --- |
| vagrant-libvirt | 192.168.121.0/24 | All four guests on ens5 |
| wglab-home | 10.250.10.0/24 | Both clients and router |
| wglab-wan | 10.250.20.0/24 | Router and gateway |
| wglab-private1 | 10.250.40.0/24 | Gateway only |
| wglab-private2 | 10.250.50.0/24 | Gateway only |

Management DHCP supplies the default gateway at `192.168.121.1`. SSH and package downloads use that path. The simulated WAN is internal. The router handles outer NAT. The gateway forwards only approved IPv4 pairs between its WireGuard peers. WireGuard uses `10.250.30.0/24` for the gateway and enabled clients. The [tunnel design](wireguard.md) keeps the WAN endpoint reachable through the home router.

## From inventory alias to guest NIC

1. Ansible reads group membership from `inventory/hosts.yml`, shared values from `inventory/group_vars/all.yml`, and interface definitions from `inventory/host_vars/<alias>.yml`.
2. The SSH helper resolves its own project directory and checks each required guest with Vagrant. It writes the four SSH blocks to a temporary file before replacing `ansible/ssh_config`. Private keys stay in their original locations. The generated file inherits Vagrant's per-host SSH settings and is excluded from Git.
3. Preflight checks the complete target set, SSH transport, static address uniqueness, and intended interface layout. The controller reads the domain UUID from `.vagrant/machines/<alias>/libvirt/id` and queries the running KVM domain through read-only Libvirt XML.
4. Guest facts must match the expected hostname, Ubuntu release, virtualization role, management path, and MAC address for each Libvirt network. A device named `ens6` can still be attached to the wrong network.
5. The configuration play uses guest privilege escalation after validation. Run the controller as your regular user. Keep inventory, Vagrant state, and SSH configuration under trusted control.

## Extending the lab

The clients group controls home VM selection. WireGuard membership is separate. Follow the [onboarding guide](wireguard-multiple-peers.md) to add a peer without editing guest keys or scripts.
