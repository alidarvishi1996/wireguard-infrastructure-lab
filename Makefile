.DEFAULT_GOAL := help
.PHONY: help ssh configure base wireguard wireguard-check wireguard-verify verify
help:
	@echo "Targets: up inventory ping deploy onboard test ssh base configure wireguard-check wireguard wireguard-verify verify"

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

.PHONY: up inventory ping deploy onboard test
up:
	@hosts=$$(python3 ansible/scripts/lab-hosts.py) && vagrant up $$hosts --provider=libvirt

inventory:
	cd ansible && ansible-inventory --graph

ping: ssh
	cd ansible && ansible lab -m ansible.builtin.ping

deploy: up
	$(MAKE) configure
	$(MAKE) verify

export CLIENT
onboard:
	@python3 ansible/scripts/lab-hosts.py "$$CLIENT" >/dev/null
	$(MAKE) deploy

test:
	python3 -B -m unittest discover -s tests
