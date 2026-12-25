# Following a packet through the lab

Trace an ICMP echo request from `client-admin` to `gateway`. The same path applies to `client-dev` with source address `10.250.10.20`.

## 1. Select the route

Run these commands inside `client-admin`.

```bash
ip -4 rule
ip -4 route show table local
ip -4 route show table main
ip -4 route get 10.250.10.10
ip -4 route get 10.250.10.20
ip -4 route get 10.250.20.10
ip link show ens6
ip neigh show dev ens6
```

Routing policy rules determine which tables the kernel consults. The local table contains addresses owned by the guest and broadcast entries. In the main table, the kernel typically creates a connected route for `10.250.10.0/24` when Netplan assigns `10.250.10.10/24` to `ens6`.

| Destination | Decision | Next hop |
| --- | --- | --- |
| 10.250.10.10 | Local delivery, usually shown as `local` via `lo` | None |
| 10.250.10.20 | Connected home network | The peer itself |
| 10.250.20.10 | Static WAN route via ens6 | 10.250.10.1 |

The WAN route wins over the management default because /24 is more specific than /0. Traffic without a more specific route uses the DHCP gateway at `192.168.121.1`.

## 2. Resolve the next-hop MAC

Ethernet delivers a frame within a single link. If the neighbor cache lacks a usable entry, ARP broadcasts a request for the next hop's IPv4 address. A direct ping to `client-dev` needs the MAC of `10.250.10.20`. A ping to the gateway needs the MAC of `10.250.10.1`, the router's LAN interface.

In the second case, the Ethernet frame targets the router while the IP packet targets `10.250.20.10`. A warm neighbor cache can explain why a capture shows ICMP without an ARP exchange.

## 3. Forward and translate

The router receives the frame on `ens6`. IPv4 forwarding allows it to send the packet through its connected WAN route on `ens7`. A router decrements TTL by one during forwarding. A packet arriving with TTL 64 should leave with TTL 63. Expiry normally produces ICMP Time Exceeded, the mechanism used by traceroute.

The postrouting rule matches a home source, a simulated WAN destination, and output interface `ens7`. Masquerade is source NAT that selects the outgoing interface's address. The router also builds a new Ethernet frame for the WAN link.

| Observation point | Request source | Request destination |
| --- | --- | --- |
| router ens6 | 10.250.10.10 | 10.250.20.10 |
| router ens7 | 10.250.20.20 | 10.250.20.10 |
| gateway ens6 | 10.250.20.20 | 10.250.20.10 |

## 4. Follow the reply

The gateway sees a directly connected sender and replies to `10.250.20.20`. Connection tracking records the NAT mapping. On the return path the router reverses the translation, restoring the destination to `10.250.10.10` before routing the reply to the LAN.

Without source translation, the gateway would receive a request from a home address. Its default route would normally send the reply toward management. Adding a dedicated home route would hide that failure and defeat the purpose of this exercise.

Inspect the mapping from a privileged session **inside the router** while ping is running.

```bash
conntrack -L -p icmp
nft list table ip lab_nat
```

NAT rules establish a mapping for a flow. Their counters need not increment for every echo request in that flow.

## 5. Compare captures

Open two privileged sessions inside the router and run one command in each.

```bash
tcpdump -p -eni ens6 -vv 'arp or icmp'
tcpdump -p -eni ens7 -vv 'arp or icmp'
```

Generate traffic from `client-admin`.

```bash
ping -I ens6 -c 3 10.250.20.10
traceroute -I -i ens6 10.250.20.10
```

Match echo sequence numbers across captures. Compare the Ethernet addresses shown by `-e`, the numeric IP addresses shown by `-n`, and the TTL shown by `-vv`. Use Ctrl+C to stop each capture.

## Routing to private services

On admin, `ip route get 10.250.40.20` should select wg0 and preferred source 172.16.30.6. A service /32 wins over the management default. On frontier, `ip route get 172.16.30.6` should use the static VPN /24 via 10.250.40.10. Losing this route can leave the SYN visible while the reply follows management.

On the router, use `conntrack -E -p udp` during tunnel initiation and `conntrack -L -p udp --dport 41194` afterwards. Compare original and reply tuples. The two clients can share one translated address while retaining distinct source ports. UDP mappings expire after inactivity. Keepalives refresh reachability. On gateway, `conntrack -L -p tcp --dport 80` instead shows the inner web flows. There is no second source translation.

[Documentation index](README.md)
