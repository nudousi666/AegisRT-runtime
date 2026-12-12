# openEuler VM provenance

Source image:

```text
https://repo.openeuler.org/openEuler-24.03-LTS/virtual_machine_img/x86_64/openEuler-24.03-LTS-x86_64.qcow2.xz
SHA-256 c6af522d36d659b66da668cc4eb86b032a9cff05a95a0e37505a63e70ed585dc
```

The project SSH public key was injected into the root user's
`.ssh/authorized_keys` offline before the qcow2 image was converted to
`monolithicSparse` VMDK with `qemu-img`.

VMware configuration:

```text
guestOS: other5xlinux-64
memory: 4096 MiB
CPUs: 2
disk: SCSI LSI Logic
network: e1000, NAT
firmware: BIOS
```

The image originally booted with cgroup v1. The following persistent kernel
arguments were added through GRUB:

```text
systemd.unified_cgroup_hierarchy=1 cgroup_no_v1=all
```

After reboot, `/sys/fs/cgroup` was mounted as `cgroup2`, and the `cpu`, `memory`,
and `pids` controllers were delegated for Runtime isolation.
