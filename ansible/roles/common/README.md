# Common guest tools

Run from `ansible/` after SSH and preflight succeed.

```bash
ansible-playbook playbooks/common.yml
```

The role installs iproute2, iputils-ping, curl, vim, and ethtool. The WireGuard role installs tcpdump on VPN nodes. The router also receives conntrack. APT reuses its cache for one hour and requests no distribution upgrade.

If guest sudo reports an unsupported `requiretty` setting, the role removes the standalone `Defaults:vagrant !requiretty` line from `/etc/sudoers.d/99-vagrant`. It validates the candidate with visudo and backs up the original. Passwordless escalation must already work.

See [guest access troubleshooting](../../../docs/troubleshooting.md#vagrant-ssh-and-preflight).
