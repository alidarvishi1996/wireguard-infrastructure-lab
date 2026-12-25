#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
unset VAGRANT_CWD VAGRANT_VAGRANTFILE
tmp=$(mktemp ansible/ssh_config.XXXXXX)
trap 'rm -f "$tmp"' EXIT
hosts=$(python3 ansible/inventory/lab.py --hosts)
while IFS= read -r vm; do
    if ! status=$(vagrant status "$vm" --machine-readable) ||
       ! grep -Fq ",$vm,state,running" <<< "$status"; then
        echo "$vm missing or stopped. Check vagrant status $vm (libvirt)." >&2
        exit 1
    fi
    block=$(vagrant ssh-config "$vm") || { echo "SSH lookup failed for $vm" >&2; exit 1; }
    if ! awk -v vm="$vm" '
        $1=="Host" {hosts++; alias_ok=($2==vm && NF==2)}
        $1=="HostName" {addr=($2 ~ /^192\.168\.121\.[0-9]+$/ && $2!="192.168.121.1")}
        $1=="IdentityFile" {key=1}
        END {exit !(hosts==1 && alias_ok && addr && key)}' <<< "$block"; then
        echo "Unexpected SSH configuration for $vm" >&2
        exit 1
    fi
    printf '%s\n\n' "$block" >> "$tmp"
done <<< "$hosts"
mv -f "$tmp" ansible/ssh_config
echo "Updated ansible/ssh_config"
