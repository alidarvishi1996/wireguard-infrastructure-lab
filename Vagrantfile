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

  # Lab Networks
  networks = {
    home:     "wglab-home",
    wan:      "wglab-wan",
    private1: "wglab-private1",
    private2: "wglab-private2"
  }

  # Virtual Machines
  machines = {
    "client-admin" => {
      cpus: 1,
      memory: 1024,
      interfaces: {
        home: "10.250.10.10"
      }
    },

    "client-dev" => {
      cpus: 1,
      memory: 1024,
      interfaces: {
        home: "10.250.10.20"
      }
    },

    "router" => {
      cpus: 1,
      memory: 768,
      interfaces: {
        home: "10.250.10.1",
        wan:  "10.250.20.20"
      }
    },

    "gateway" => {
      cpus: 2,
      memory: 1536,
      interfaces: {
        wan:      "10.250.20.10",
        private1: "10.250.40.10",
        private2: "10.250.50.10"
      }
    },

    "frontier" => {
      cpus: 1,
      memory: 768,
      interfaces: {
        private1: "10.250.40.20"
      }
    },

    "backend" => {
      cpus: 1,
      memory: 768,
      interfaces: {
        private2: "10.250.50.20"
      }
    }
  }

  # Define Virtual Machines
  machines.each do |name, spec|

    config.vm.define name do |node|

      node.vm.hostname = name

      node.vm.provider :libvirt do |libvirt|
        libvirt.cpus = spec[:cpus]
        libvirt.memory = spec[:memory]
      end

      spec[:interfaces].each do |network, address|

        node.vm.network :private_network,
          ip: address,
          auto_config: false,
          libvirt__network_name: networks[network],
          libvirt__forward_mode: "veryisolated",
          libvirt__dhcp_enabled: false

      end
    end
  end
end