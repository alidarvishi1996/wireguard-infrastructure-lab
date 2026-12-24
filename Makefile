.DEFAULT_GOAL := help
.PHONY: help ssh configure base wireguard wireguard-check wireguard-verify verify
help:
	@echo "Targets: ssh base configure wireguard-check wireguard wireguard-verify verify"

ssh:
	./ansible/scripts/generate-ssh-config.sh

configure: ssh
	cd ansible && ansible-playbook playbooks/site.yml

base: ssh
	cd ansible && ansible-playbook playbooks/site.yml --skip-tags wireguard

wireguard: ssh
	cd ansible && ansible-playbook playbooks/wireguard.yml

wireguard-check: ssh
	cd ansible && ansible-playbook playbooks/wireguard.yml --check --diff

wireguard-verify: ssh
	cd ansible && ansible-playbook playbooks/verify-wireguard.yml

verify: ssh
	cd ansible && ansible-playbook playbooks/verify.yml
