#!/usr/bin/env python3
"""Send a Wake-on-LAN magic packet on a local IPv4 network."""
import argparse
import ipaddress
import re
import socket

def magic_packet(mac):
    compact = mac.replace(":", "").replace("-", "")
    if not re.fullmatch(r"[0-9a-fA-F]{12}", compact):
        raise ValueError("MAC must contain six hexadecimal octets")
    address = bytes.fromhex(compact)
    if address == bytes(6) or address[0] & 1:
        raise ValueError("A unicast device MAC is required")
    return b"\xff" * 6 + address * 16

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mac", required=True)
    parser.add_argument("--broadcast", required=True)
    parser.add_argument("--source", required=True, help="Local LAN IPv4 address")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    packet = magic_packet(args.mac)
    destination = str(ipaddress.IPv4Address(args.broadcast))
    source = str(ipaddress.IPv4Address(args.source))
    if args.dry_run:
        print("DRY_RUN: valid 102-byte packet; nothing sent")
        return
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind((source, 0))
        sock.sendto(packet, (destination, 9))
    print("WOL packet sent; power-on is not yet verified")

if __name__ == "__main__":
    main()
