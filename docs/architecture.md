# Architecture and trust boundaries

[Documentation index](README.md) · [Complete topology](../README.md#architecture) · [Addresses](desired-state.md)

## Underlay and overlay

```mermaid
flowchart LR
  subgraph Client
    P["Inner HTTP<br/>172.16.30.6 → 10.250.40.20"] --> E["wg0 encryption"]
  end
  subgraph Underlay
    U["UDP 10.250.10.10:dynamic<br/>→ 10.250.20.10:41194"] --> N["router SNAT"]
    N --> T["UDP 10.250.20.20:mapped<br/>→ 10.250.20.10:41194"]
  end
  E --> U
  T --> G["Gateway decrypts on wg0<br/>Checks forward policy"]
  G -->|Plain HTTP on ens7| F["frontier ens6<br/>Source 172.16.30.6"]
  classDef tunnel fill:#103b53,color:#effaff,stroke:#39bad1
  class E,U,N,T tunnel
```

The home router sees encrypted UDP and outer headers. It cannot inspect the inner HTTP request. The gateway can inspect the decrypted packet. The server sees the original tunnel address because the gateway routes without masquerade. Management DHCP on ens5 is a separate path. Run `ip route get 10.250.40.20` on admin and expect wg0. On frontier, `ip route get 172.16.30.6` should show 10.250.40.10 via ens6.

## HTTP request and reply

```mermaid
sequenceDiagram
  participant A as Application
  participant L as Linux routing
  participant C as Client wg0
  participant R as Home router
  participant G as Gateway wg0
  participant F as Routing and nftables
  participant W as Private Nginx
  A->>L: TCP SYN to 10.250.40.20 port 80
  L->>C: Select wg0 and source 172.16.30.6
  C->>R: Encapsulate in encrypted UDP
  R->>G: SNAT to 10.250.20.20 and mapped port
  G->>F: Authenticate and decrypt
  F->>W: Original direction, web_users, TCP 80 via ens7
  W-->>F: SYN-ACK via 10.250.40.10
  F-->>G: Established reply to current member
  G-->>R: Encrypt to learned endpoint
  R-->>C: Reverse outer NAT
  C-->>L: Decapsulate
  L-->>A: Deliver SYN-ACK
  A->>W: ACK and HTTP GET along the same authorized path
  W-->>A: HTTP 200 through the same reverse path
```

The final arrows abbreviate the preceding hops. Only the client-to-gateway leg is encrypted. The server's VPN return route removes the need for inner NAT.
