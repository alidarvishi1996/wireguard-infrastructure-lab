.DEFAULT_GOAL := help
.PHONY: help validate inventory status up ssh ping configure provision network services web base wireguard firewall wireguard-check wireguard-verify verify test test-vpn test-firewall test-web lint onboard deploy docs docs-check reboot-test
export CLIENT
export CONFIRM
help:
	@echo "Local       validate inventory test lint docs docs-check"
	@echo "Machines    status up ssh ping deploy onboard CLIENT=client-dev"
	@echo "Configure   provision configure base network services web wireguard firewall"
	@echo "Verify      wireguard-check verify test-vpn test-firewall test-web wireguard-verify"
	@echo "Opt in      reboot-test CONFIRM=reload"
validate:
	python3 ansible/inventory/lab.py --validate
	cd ansible && ansible-inventory --list >/dev/null
inventory: validate
	cd ansible && ansible-inventory --graph
status: validate
	vagrant status
up: validate
	@hosts=$$(python3 ansible/inventory/lab.py --hosts) && vagrant up $$hosts --provider=libvirt
ssh: validate
	./ansible/scripts/generate-ssh-config.sh
ping: ssh
	cd ansible && ansible lab -m ansible.builtin.ping
configure: ssh
	cd ansible && ansible-playbook playbooks/site.yml
provision: configure
base: ssh
	cd ansible && ansible-playbook playbooks/site.yml --skip-tags wireguard,services
network services wireguard verify: ssh
	cd ansible && ansible-playbook playbooks/$@.yml
web: services
firewall: validate
	LAB_FOCUS=gateway $(MAKE) wireguard
wireguard-check: ssh
	cd ansible && ansible-playbook playbooks/wireguard.yml --check --diff
wireguard-verify: ssh
	cd ansible && ansible-playbook playbooks/verify-wireguard.yml
test-vpn: wireguard-verify
test-web: ssh
	cd ansible && ansible-playbook playbooks/verify-web.yml
test-firewall: test-web
deploy: up
	$(MAKE) configure
	$(MAKE) verify
onboard: validate
	@case "$$CLIENT" in client-*) ;; *) echo "Use CLIENT=client-name"; exit 1;; esac
	LAB_FOCUS="$$CLIENT" $(MAKE) up
	LAB_FOCUS="$$CLIENT" $(MAKE) configure
test:
	python3 -B -m unittest discover -s tests
lint: validate test docs-check
	ruby -c Vagrantfile
	bash -n ansible/scripts/generate-ssh-config.sh
	cd ansible && for p in playbooks/*.yml; do ansible-playbook "$$p" --syntax-check || exit 1; done
docs docs-check:
	python3 -B ansible/scripts/docs.py $@
reboot-test: validate
	@test "$$CONFIRM" = reload
	@set -e; for vm in $$(python3 ansible/inventory/lab.py --hosts); do vagrant reload "$$vm"; $(MAKE) verify; done
