"""Resolves the model server's host to addresses inside the network."""

import socket
from collections.abc import Callable, Sequence
from ipaddress import ip_address, ip_network

from model_client.errors import AddressRefused, ServerUnavailable

Resolver = Callable[[str], Sequence[str]]

# `ip_address(...).is_private` also holds for link-local, unspecified and tunnelled ranges, and a
# Teredo or 6to4 address carries a public one. An IPv4-mapped address is in none of these networks.
NETWORKS_INSIDE = tuple(
    ip_network(block)
    for block in (
        "127.0.0.0/8",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "::1/128",
        "fc00::/7",
    )
)


def resolve_host(host: str) -> Sequence[str]:
    found = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(entry[4][0]) for entry in found))


def addresses_inside(host: str, resolve: Resolver) -> Sequence[str]:
    """Every address of the host, refused where any one of them is outside the network."""
    try:
        addresses = resolve(host)
    except OSError as error:
        raise ServerUnavailable(f"model server host {host} does not resolve") from error
    for address in addresses:
        if not any(ip_address(address) in network for network in NETWORKS_INSIDE):
            raise AddressRefused(f"model server host {host} resolves outside the network")
    return addresses
