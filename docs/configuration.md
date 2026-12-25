# Configuration and access policies

[Documentation index](README.md) · [Authoritative YAML](../lab.yml) · [Generated tables](desired-state.md)

## From declarations to guests

```mermaid
flowchart TD
  C["Clients and groups"] --> V["Validate lab.yml"]
  N["Networks and services"] --> V
  P["Peer and service policies"] --> V
  V --> I["Dynamic Ansible inventory"]
  I --> J["Roles and Jinja2"]
  J --> W["Peer AllowedIPs"] --> R["Linux routes"]
  J --> S["Named IPv4 sets"] --> F["Stateful forward rules"]
  I --> T["Expected access matrix"]
  R & F --> X["Guest probes and log evidence"]
  T --> X
```

The compiler checks unique names, addresses, non-overlapping private networks, interface order, identifiers, listeners and references. YAML duplicate keys are errors. Never edit generated inventory or store private material in the model. Run `make validate` before applying changes.

## Grant and revoke

In clients.client-dev change groups to `[developers, web_users, admins]` to allow web ping. Remove admins to revoke ping. Use `[developers]` to remove HTTP too. Adding web_users restores HTTP. If no service permission remains, the service route disappears. An empty set matches nobody.

For a new permission, declare a group in access_groups, add the group to authorized clients and add a rule to policies. This example grants a second HTTP port after adding 8080 to services.web.ports.

```yaml
- name: web-preview
  enabled: true
  group: developers
  destination: web
  protocol: tcp
  ports: [8080]
```

Change ports to a list such as `[8080, "8100-8110"]` for multiple permitted ports or ranges. A grant does not create listeners. UDP is supported by the filter. ICMP supports `types: [echo-request]`. Add `subnet: true` only when the client needs the entire declared private network routed to the gateway. The firewall continues to authorize only the named service. Disable a rule with `enabled: false`. Disable dependent policies before disabling a service.

## Additional internal service

Add this entry under services to create a dedicated Nginx guest. Use a unique address, name and listener list. Add a policy referring to preview as destination.

```yaml
preview:
  enabled: true
  host: web-preview
  network: private_web
  address: 10.250.40.30
  type: nginx
  ports: [8080]
```

Use one site per web VM. Names must start with web- except for the existing frontier alias. Additional private networks require a unique wglab- bridge name, non-overlapping private CIDR, gateway and next sequential ens device. Existing guests may need an operator-planned NIC attachment before preflight. Keep existing NIC order. A different application type requires a new role and health checks.

Run `make docs && make validate && make deploy` for new guests. For existing VMs run `make provision && make verify`. Inspect `nft list set ip lab_vpn web_users` on gateway and `wg show wg0 allowed-ips` on clients. See [onboarding](wireguard-multiple-peers.md).
