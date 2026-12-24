# IPv4 forwarding

Run from `ansible/` with the `ansible.posix` collection installed.

```bash
ansible-playbook playbooks/site.yml --tags forwarding
```

On the router, `ansible.posix.sysctl` sets `net.ipv4.ip_forward=1` in memory and in `/etc/sysctl.d/99-lab-router.conf`. It avoids a global sysctl reload. The role reads the runtime value on every guest and fails if a client or the gateway has forwarding enabled.

The [router phase](../../playbooks/router.yml) also runs the [nftables role](../nftables/README.md).

The separate gateway tasks run only during WireGuard deployment after the packet filter succeeds. A dedicated boot unit applies the filter before loading /etc/wireguard/lab-forwarding.conf. The router phase checks forwarding on home clients and leaves the gateway to the tunnel phase.
