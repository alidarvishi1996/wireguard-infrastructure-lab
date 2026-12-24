# Router source NAT

Run from `ansible/` after configuring guest links and IPv4 forwarding.

```bash
ansible-playbook playbooks/site.yml --tags nftables
```

The [router inventory](../../inventory/host_vars/router.yml) defines `nat_enabled`, `nat_table`, `nat_source`, `nat_destination`, and `nat_interface`. Preflight restricts these values to the lab topology. The router must support `destroy table` and reserve the complete `ip lab_nat` table for this role.

The role replaces a recognized manual definition in `/etc/nftables.conf` with an include of `/etc/nftables.d/lab.nft`. It validates the transaction with `nft -c` and compares the live table without packet counts. Only a mismatch triggers replacement of the lab table.

The service is enabled at boot. An inactive unit uses a temporary startup override to avoid replaying the global configuration during activation. The role never restarts the service. See [NAT recovery](../../../docs/troubleshooting.md#diagnose-forwarding-and-nat) before changing service state.

The gateway uses separate vpn tasks and owns the IPv4 lab_vpn forward table. The VPN startup unit loads this transaction independently of the router NAT configuration. See [forwarding policy](../../../docs/wireguard-multiple-peers.md).
