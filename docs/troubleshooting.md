# Troubleshooting and recovery

## Vagrant, SSH, and preflight

- **Vagrant reports a warning.** If `[fog][WARNING] Unrecognized arguments: libvirt_ip_command` appears alongside the expected running guests, check SSH separately. The status output alone cannot establish SSH readiness.
- **SSH fails.** From the project root, check `vagrant status`. From `ansible/`, run `./scripts/generate-ssh-config.sh` and then `ssh -F ./ssh_config client-admin hostname`. On generation failure the old file remains in place. Resolve the error before reusing it.
- **MAC mismatch.** From the project root, run `virsh --readonly -c qemu:///system domiflist "$(cat .vagrant/machines/router/libvirt/id)"`. Compare each network and MAC with `ip -br link` inside the router. Investigate changed attachments before editing inventory.
- **Privilege escalation fails.** Check sudo and visudo through the guest console. Keep an existing administrative session open until passwordless access is confirmed. The common role requires working escalation.
- **APT fails.** Check the guest's management default route, DNS, and repository access. A fresh image may lack the cache or tools needed for a complete dry run.

## Recover guest networking

Use the affected guest's console with guest root privileges. If SSH drops after the rollback timer starts, allow at least 180 seconds for restoration before retrying.

```bash
systemctl list-timers --all | grep lab-net
journalctl -u lab-net-rollback.service -b
ls -lt /etc/netplan/
netplan get
networkctl status ens6
ip -4 route
```

The activation handler attempts an immediate restore on ordinary failures. The guest timer provides a second recovery path if SSH disappears. An interruption before the timer is armed or a guest reboot can prevent automatic recovery.

1. Inspect the timestamped backup of `60-lab.yaml`. Restore the appropriate version under its original name with owner `root:root` and mode `0600`. On first installation without a backup, move the new file outside `/etc/netplan/`.
2. Run `netplan generate`. Resolve validation errors before proceeding.
3. Run `networkctl reload` and reconfigure only the guest's lab interfaces. For example, on the router use `networkctl reconfigure ens6 ens7`.
4. Check for residual addresses, especially on previously unmanaged devices. Confirm SSH and repeat preflight. Leave `ens5` and `50-cloud-init.yaml` untouched.

## Diagnose forwarding and NAT

Run these checks as root **inside the router**.

```bash
sysctl net.ipv4.ip_forward
systemctl cat nftables
systemctl is-active nftables
systemctl is-enabled nftables
nft -c -f /etc/nftables.conf
nft -s list table ip lab_nat
ls -lt /etc/nftables.conf* /etc/nftables.d/
```

If migration stops on a custom inline table or wildcard include, trace existing include paths and rule ownership first. The role requires exclusive ownership of `ip lab_nat`. A rejected atomic transaction leaves the previous kernel rules in place. The rescue block attempts to restore affected files.

**Avoid stopping or restarting nftables.** The unit's ExecStop may flush the entire ruleset. For an inactive service, the role loads the lab table directly and temporarily sets ExecStart to `/usr/bin/true` for activation. Always check the live rules as well as service state.

After an interrupted run, inspect `/run/systemd/system/nftables.service.d/99-lab.conf`. If the role's temporary override remains, remove only that verified override and run `systemctl daemon-reload` in the guest. The standard boot configuration may still contain an existing global flush directive.

### Restore a previous NAT configuration

Restore matching backups of the main file and include. If the previous configuration was inline, set the newly created include aside. Validate the main file with `nft -c -f /etc/nftables.conf` without loading it globally.

For a live rollback, prepare a separate transaction containing only `destroy table ip lab_nat` and the previous definition of that table. If the table was previously absent, the destroy statement alone is sufficient. Review the isolated file, validate it with `nft -c -f`, and apply only that file with `nft -f`. Repeat verification.

If the client reaches the router but cannot reach the gateway, check route selection, forwarding, captures on both router interfaces, and conntrack in order. Preserve the gateway's lack of a dedicated home route.

## WireGuard

For service ownership, key conflicts, UDP captures, stale handshakes and rollback, follow the [tunnel recovery procedure](wireguard.md#diagnosis-and-recovery). Do not share private key files or unredacted configuration.

## Trace a web failure

On admin run `curl --noproxy '*' --interface wg0 -v --max-time 5 http://10.250.40.20/`. Check `ip route get 10.250.40.20` first. On gateway compare `tcpdump -pni wg0 host 10.250.40.20` with `tcpdump -pni ens7 host 10.250.40.20`. Only the former seeing packets suggests a routing or forward decision. On frontier, inspect `journalctl -b -u nginx`, the access log and return route. An immediate refusal suggests a listener problem. A timeout alone cannot locate a drop.

[Documentation index](README.md)
