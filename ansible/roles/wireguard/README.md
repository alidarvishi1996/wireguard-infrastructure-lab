# WireGuard role

Use the [guarded playbooks](../../../docs/wireguard.md) from the project root through `make wireguard` or `make wireguard-verify`. Keep the linear strategy and the entire peer group in the same batch.

| Input | Meaning |
| --- | --- |
| `wireguard_enabled` | Explicit opt-in via the node group |
| `wireguard_interface`, `wireguard_address` | Guest device and IPv4 interface prefix |
| `wireguard_listen_port` | Gateway UDP port, omitted on clients |
| `wireguard_peers` | Derived list. Do not define by hand |
| `wireguard_network` | Boundary for all overlay addresses and allowed prefixes |
| `wireguard_endpoint_ip`, `wireguard_nat_ip` | Expected remote listener and translated sender |
| `wireguard_underlay_device`, `wireguard_next_hop`, `wireguard_management_device` | Expected physical paths |
| `wireguard_handshake_age` | Maximum handshake age in seconds, default 180 |
| `wireguard_cache_valid_time` | APT cache lifetime in seconds, default 3600 |

Preflight imports `tasks/validate.yml`. The main tasks install tools, prepare identities, plan all peers, activate gateways before clients, and test the tunnel. The template contains only a key placeholder and public configuration. The guest helper handles file creation, namespace validation and service rollback in one process so no secret or backup travels through Ansible. Activation is synchronous to keep the previous configuration available for recovery.

The group enables VPN membership. Per-client `wireguard_allow_inter_peer` defaults to false. Only the gateway declares a listen port. The shared keepalive is `wireguard_persistent_keepalive`. See [peer lifecycle](../../../docs/wireguard-multiple-peers.md) before changing `wireguard_revoked_keys`.
