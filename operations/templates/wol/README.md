# Local Wake-on-LAN sender

Uses Python standard library only. Run on an always-on device on the target computer's local network through an existing authenticated remote connection.

`python3 wake_pc.py --mac TARGET_UNICAST_MAC --broadcast LAN_BROADCAST --source LOCAL_LAN_IPV4 --dry-run`

Remove `--dry-run` to transmit one UDP magic packet to port 9. No public inbound port is needed. The target must support WOL with suitable firmware and adapter settings and standby power. Keep actual MAC addresses, network addresses and remote access details private.

Validation: packet contents and length verified with a synthetic locally administered MAC; malformed, zero and multicast MAC inputs rejected. No target packet was transmitted during installation. Hardware capability, target identity and wake-up verification remain pending. Do not shut down the target for testing before recovery access is arranged.

Rollback: remove the helper. No service, firewall, router or power configuration is changed by installation.
