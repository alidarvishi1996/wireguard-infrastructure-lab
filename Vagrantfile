require "json"
require "ipaddr"
require "open3"

raw, status = Open3.capture2("python3", File.join(__dir__, "ansible/inventory/lab.py"), "--machines")
abort "Invalid lab configuration" unless status.success?
machines = JSON.parse(raw, symbolize_names: false)

Vagrant.configure("2") do |config|

  # Base Box
  config.vm.box = "cloudsoe/ubuntu-26.04"
  config.vm.box_version = "202611.15.0"
  config.vm.box_check_update = false

  # Disable shared folders
  config.vm.synced_folder ".", "/vagrant", disabled: true

  # Libvirt Provider
  config.vm.provider :libvirt do |libvirt|
    libvirt.driver = "kvm"
    libvirt.storage_pool_name = "default"
    libvirt.management_network_name = "vagrant-libvirt"
    libvirt.management_network_address = "192.168.121.0/24"
  end

  # Define Virtual Machines
  machines.each do |name, spec|

    config.vm.define name do |node|

      node.vm.hostname = name

      node.vm.provider :libvirt do |libvirt|
        libvirt.cpus = spec["cpus"]
        libvirt.memory = spec["memory"]
      end

      spec["interfaces"].each do |link|

        node.vm.network :private_network,
          ip: link["ip"],
          netmask: IPAddr.new("255.255.255.255").mask(link["prefix"]).to_s,
          auto_config: false,
          libvirt__network_name: link["network"],
          libvirt__forward_mode: "veryisolated",
          libvirt__dhcp_enabled: false

      end
    end
  end
end
