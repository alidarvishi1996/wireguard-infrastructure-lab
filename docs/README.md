# Lab documentation

Start with the [project overview and complete topology](../README.md#architecture). Run `make inventory` to compare current guests with the [generated desired state](desired-state.md).

| Question | Guide |
| --- | --- |
| Which packet travels on each link? | [Architecture, underlay, overlay and HTTP sequence](architecture.md) |
| How does Linux select a route and translate a reply? | [Routing, NAT, conntrack and packet captures](networking.md) |
| How are identities and sessions established? | [WireGuard and handshake](wireguard.md) |
| How do I add or disable a client? | [Peer lifecycle and onboarding sequence](wireguard-multiple-peers.md) |
| How does a group become a firewall permission? | [Configuration model and policy pipeline](configuration.md) |
| Why was a packet denied? | [Stateful decision flow and security](firewall.md) |
| Which commands change guests? | [Workflow, migration and internal services](automation.md) |
| What proves access and persistence? | [Testing](testing.md) and [troubleshooting](troubleshooting.md) |

Use `make docs-check` after editing configuration. Read the actual verification recap before drawing conclusions about a running environment.

See the [implementation review and file inventory](implementation.md).
