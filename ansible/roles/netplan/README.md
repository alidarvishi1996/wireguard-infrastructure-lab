# Guest lab interfaces

Run from `ansible/` on guests using systemd-networkd.

```bash
ansible-playbook playbooks/network.yml
```

The role reads `network_interfaces` from each guest's inventory variables. Each entry defines a device name, Libvirt network, and address list. DHCP flags default to false. Routes are optional. The [client-admin inventory](../../inventory/host_vars/client-admin.yml) illustrates the static WAN route.

The role parses the rendered YAML and validates the merged Netplan tree in a temporary guest directory. It manages only `/etc/netplan/60-lab.yaml` with ownership `root:root` and mode `0600`. It leaves management DHCP and cloud-init configuration in place.

A file change triggers the activation handler. The handler arms a 180-second guest timer, generates configuration, reloads networkd, reconfigures lab links, and confirms addresses over SSH before cancelling the timer. The play flushes handlers before continuing.

See [network recovery](../../../docs/troubleshooting.md#recover-guest-networking) for backup restoration and timer limitations.
