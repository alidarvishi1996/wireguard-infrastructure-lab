# Validation and verification

## Local checks

Run from `ansible/`. These commands inspect project files without connecting to guests.

```bash
bash -n scripts/generate-ssh-config.sh
ansible-inventory --graph
ansible-inventory --host router
for play in playbooks/*.yml; do ansible-playbook "$play" --syntax-check || break; done
ansible-playbook playbooks/site.yml --list-tags
```

## Guest checks

Follow the [startup sequence](../README.md#start-with-a-running-lab). Ansible ping tests SSH and Python. Preflight checks guest identity and topology. After configuration, run `ansible-playbook playbooks/verify.yml` to test ICMP, routing, forwarding, and NAT.

| Source | Probe targets | Expected path |
| --- | --- | --- |
| client-admin | 10.250.10.1, 10.250.10.20, 10.250.20.10 | ens6, via 10.250.10.1 for WAN |
| client-dev | 10.250.10.1, 10.250.10.10, 10.250.20.10 | ens6, via 10.250.10.1 for WAN |
| router | Both clients and 10.250.20.10 | ens6 for home, ens7 for WAN |
| gateway | 10.250.20.20 | Directly through ens6 |

Verification checks the kernel's route selection and binds each ping to the expected device. It also checks the absence of a dedicated home route on the gateway, reads the router's NAT table, and checks whether nftables is enabled and active.

### Evidence of source translation

A capture on the gateway accepts echo requests from `10.250.20.20` to `10.250.20.10`. Each client sends a distinct payload.

| Client | Payload | ICMP length | IPv4 total length |
| --- | --- | --- | --- |
| client-admin | 97 bytes | 105 bytes | 125 bytes |
| client-dev | 98 bytes | 106 bytes | 126 bytes |

The calculation assumes an 8-byte ICMP header and a 20-byte IPv4 header. Run the test without competing probes of the same sizes. A slow capture startup can cause a timeout. Compare [manual captures](networking.md#5-compare-captures) if necessary.

Verification should report zero changes. It generates traffic and temporary neighbor and connection-tracking entries. Run `ansible-playbook playbooks/site.yml` again to check convergence separately.

## Compare controller state

Take the baseline **after** Vagrant provisioning and before Ansible configuration. Use your ordinary account in the project root.

```bash
mkdir -p .ansible
host_snapshot() {
  ip -brief address
  ip -4 route show table all
  ip -6 route show table all
  ip rule
  resolvectl status
  virsh --readonly -c qemu:///system net-list --all
  docker network ls
  wg show interfaces
}
host_snapshot > .ansible/before.txt
```

After verification, return to the project root in the same shell.

```bash
host_snapshot > .ansible/after.txt
diff -u .ansible/before.txt .ansible/after.txt
```

An empty diff indicates agreement for the data collected. Review lease and route expiry changes separately. Missing commands or insufficient permissions leave those checks inconclusive. If your account already has read access, compare `nft -s list ruleset` before and after as a separate firewall check. Do not elevate privileges on the controller.

## Tunnel acceptance

Full verification follows the WAN tests with the [WireGuard checks](wireguard.md#verification-and-persistence). Use `make wireguard-verify` from the repository root for the tunnel alone. Both paths require the complete four-host identity check.

The WAN test assigns consecutive payload sizes from 97 bytes by sorted client name. The tunnel test also observes each authorized source address at its destination. See [manual persistence tests](wireguard-multiple-peers.md#persistence-tests).
