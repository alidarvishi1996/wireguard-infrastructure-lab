# Peer lifecycle

[Documentation index](README.md) · [Identity adoption](wireguard.md#identity-and-adoption)

## Add a client

Add this entry under clients in lab.yml. The client receives gateway access and web HTTP. No peer connectivity is implicit.

```yaml
client-qa:
  enabled: true
  home: 10.250.10.30
  vpn: 172.16.30.101
  groups: [web_users]
```

Run `make validate`, `make onboard CLIENT=client-qa`, then `make provision && make verify` when all enabled guests are available. For explicit peer communication add a named entry such as `{name: admin-qa, enabled: true, clients: [client-admin, client-qa]}` under peer_policies. This permits both directions. The original source address must reach the other spoke.

```mermaid
sequenceDiagram
  participant U as Operator
  participant V as Vagrant
  participant A as Ansible
  participant C as Client
  participant G as Gateway
  U->>A: Validate client, groups and addresses
  U->>V: Create or discover selected guests
  V-->>A: SSH aliases and domain identity
  A->>C: Configure guest networking
  C->>C: Reuse or create local identity
  C-->>A: Public key only
  G-->>A: Gateway and previously managed public keys
  A->>G: Reconcile policy, forwarding and peers
  A->>C: Apply gateway key, routes and wg0 service
  U->>A: Full verification after peers return
  C->>G: Probes and authenticated traffic
  alt Repeat unchanged
    A->>G: Compare without resetting counters
  else Change permissions
    A->>G: Replace scoped policy
    A->>C: Reconcile routes when online
  else Disable client
    A->>G: Withdraw managed peer and set membership
  end
```

## Offline operation and revocation

A full run requires all enabled guests. Focused onboarding selects the requested spoke and infrastructure, retaining the complete desired policy. Missing public keys must already be associated with managed-peer comments on the gateway. A first installation requires a full deployment. Avoid --limit and skipped checks. Focused runs defer tests and route updates on absent clients.

To disable dev, retain its declaration and set enabled to false. Run `make firewall` to update the gateway even while the spoke is offline. The router and web guests must remain reachable. This command also reconciles gateway WireGuard membership. Then run `make provision` and `make verify` for the remaining machines. Peer policies with disabled endpoints become inactive. Disabling retains the VM, private key and old local configuration. Re-enable with enabled true and `make onboard CLIENT=client-dev`. A full run updates the other clients.

Removing a group only withdraws its grants. Deleting the client record is a separate operation after revocation. An unrecognized public key blocks removal. For legacy unlabelled entries, confirm the exact retiring identity with `wg show wg0 allowed-ips` and temporarily list its public key under wireguard.revoked_keys. Remove that entry after convergence. Never put a private key there. VM destruction and key rotation are separate operations.

## Persistence tests

Use [testing](testing.md) for controlled reloads. A replacement VM generates a new identity when the old files are absent. A full run replaces the previous managed identity for that hostname. Use the same hostname and retain existing lab state during ordinary upgrades.
