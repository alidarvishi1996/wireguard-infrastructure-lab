# Stateful forwarding and security

[Documentation index](README.md) · [Policy declarations](configuration.md)

## Gateway decisions

```mermaid
flowchart TD
  A["IPv4 forward hook · priority filter"] --> B{"Invalid conntrack state?"}
  B -->|Yes| D["Count and drop"]
  B -->|No| C{"wg0 → wg0 and explicit source/destination pair?"}
  C -->|Yes| Y["Count and accept"]
  C -->|No| I{"For each grant in name order"}
  I --> Q{"wg0 → service device, source in group, target service IP?"}
  Q -->|Yes| P{"Protocol and destination port or ICMP type match?"}
  P -->|Yes| O{"Original direction, new or established?"}
  O -->|Yes| Y
  Q -->|No| R{"Service device → wg0, service IP, destination in group?"}
  O -->|No| R
  P -->|No| R
  R -->|Yes| E{"Source port or echo reply, established reply direction?"}
  E -->|Yes| Y
  R -->|No| M{"More grants?"}
  E -->|No| M
  M -->|Yes| I
  M -->|No| D
  classDef pass fill:#12483e,color:#effff9,stroke:#48c9a0
  classDef deny fill:#60212b,color:#fff,stroke:#fc8793
  class Y pass
  class D deny
```

The ip lab_vpn table owns one forward base chain. The input hook handles local UDP 41194 and guest SSH separately. The forward policy drops unmatched traffic. Labeled deny counters for test cases precede the final counted drop. A drop is silent. Reject sends an error and should not be mistaken for a timeout.

Both admin and dev belong to web_users, so their original TCP requests to port 80 match. Only admin belongs to admins. Dev echo requests hit the deny counter. A private host cannot initiate a new connection through the reply rule. No catch-all established or related rule exists. Conntrack established describes observed bidirectional flow state and is distinct from a TCP socket's ESTABLISHED state. Related flows such as some ICMP errors need explicit analysis before granting access.

Both directions consult current group membership on each packet. Removal terminates forwarding for existing connections as well as new ones unless another rule still permits them. Conntrack entries age normally. No global conntrack flush is needed.

## Persistence and scope

The role compares kernel-normalized JSON against a candidate loaded inside a disposable guest namespace. It excludes handles and counters. A changed file passes nft -c before replacement. One batch replaces only lab_vpn. A rejected transaction leaves the previous kernel policy active. Investigate disk and runtime differences before reboot if activation fails.

The dedicated lab-vpn-forward unit loads policy before enabling IPv4 forwarding. Keep unconditional gateway forwarding out of other boot files. Do not restart the distribution nftables unit. Its stop action can flush unrelated rules. The ip table covers IPv4 only. Gateway IPv6 forwarding is disabled separately. The router's ip lab_nat remains independent.

Run these in a privileged gateway session.

```bash
nft list ruleset
nft list set ip lab_vpn web_users
nft -a list chain ip lab_vpn forward
systemctl status lab-vpn-forward
sysctl net.ipv6.conf.all.forwarding
```

Expect current members, scoped reply rules, a drop policy and IPv6 forwarding value 0. Handles are diagnostic only. Local services and directly attached management traffic do not pass through this chain. The lab assumes trusted management access and dedicated VMs.
