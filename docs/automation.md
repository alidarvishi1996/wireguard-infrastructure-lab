# Deployment and service operations

[Documentation index](README.md) · [Configuration](configuration.md)

## Execution boundaries

```mermaid
flowchart LR
  subgraph Controller
    M["Make targets"] --> Y["lab.yml validation"]
    Y --> V["Vagrant"]
    Y --> I["Ansible inventory"]
    V --> L["libvirt domain and NIC metadata"]
    L --> P["Preflight and SSH"]
    I --> P --> B["Playbooks and roles"]
    J["Jinja2 templates"] --> B
  end
  subgraph Guests
    B -->|SSH| N["Guest Netplan"]
    N --> G["VPN and nftables"]
    N --> S["Private Nginx"]
    S & G --> T["Guest probes"]
  end
  T --> R["Ansible results and recap"]
```

Use make up to create missing machines, make provision to configure existing machines, and make verify for read-only configuration checks plus traffic probes. make deploy runs all three. make network applies Netplan. make services runs the private web networking and Nginx phase. make wireguard reconciles VPN and policy. make firewall uses the gateway's public records while clients are offline. Run the full workflow after reconnecting.

## Migration

1. Preserve the current directory and .vagrant state. The public web-server label maps to frontier. Renaming its machine ID would break that mapping. No rename is required.
2. Run `make validate`, `make inventory` and `make status`. Compare guest MACs and IPs. Check for manual Netplan definitions of the same routes, duplicate listeners, and unowned lab_vpn tables. Resolve conflicts in the guest after taking protected backups. The project owns /etc/netplan/60-lab.yaml only.
3. For an existing lab use `make ping`, `make wireguard-check`, `make provision` and `make verify`. A new guest must be started first with make up. Review [key handling](wireguard.md). Do not use partial host limits.
4. Review the recap and repeat provision. A failure is not a distributed rollback. Inspect the affected guest and reconcile before continuing.

## Private listener

The web_server role installs Nginx on dedicated guests, removes the package default symlink, writes /etc/nginx/conf.d/lab.conf and serves /var/www/lab/index.html. It checks nginx -t before activation. A custom default site or overlapping manual listener needs operator review. A failed validation can leave the candidate on disk. Restore the timestamped backup and validate before reloading. A disabled site stops the dedicated service.

On frontier check `ss -lntp`, `nginx -t`, `systemctl is-enabled nginx` and `tail /var/log/nginx/lab-access.log`. Expect private listeners and original VPN source addresses. The address-specific bind limits the listener. It does not authenticate other machines attached to the same private LAN. No DNS or TLS is configured.

## Disposable rebuild

Only after separately approving data loss and backing up guest data, use `vagrant destroy client-admin client-dev router gateway frontier` interactively, then `make deploy`. Alternatively clone into a separate isolated Libvirt environment. Never share overlapping networks across independent labs.
