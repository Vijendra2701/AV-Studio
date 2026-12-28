"""SSRF-safe HTTPS URL, DNS IP, redirect hop, and approved provider domain validator (Section 16)."""

from __future__ import annotations

import ipaddress
import socket
from pathlib import PurePosixPath
from urllib.parse import urlparse

APPROVED_API_HOSTS: frozenset[str] = frozenset(
    {
        "api.openverse.org",
        "commons.wikimedia.org",
        "archive.org",
        "freesound.org",
        "api.pexels.com",
        "pixabay.com",
    }
)

APPROVED_MEDIA_HOST_SUFFIXES: tuple[str, ...] = (
    "openverse.org",
    "wikimedia.org",
    "archive.org",
    "freesound.org",
    "staticflickr.com",
    "pexels.com",
    "pixabay.com",
    "openmoji.org",
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "creativecommons.org",
)

BLOCKED_STREAMING_DOMAINS: tuple[str, ...] = (
    "youtube.com",
    "youtu.be",
    "spotify.com",
    "open.spotify.com",
    "music.apple.com",
    "instagram.com",
    "tiktok.com",
    "netflix.com",
    "soundcloud.com",
    "facebook.com",
    "fb.watch",
    "x.com",
    "twitter.com",
)

BLOCKED_HOSTNAMES: frozenset[str] = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "ip6-localhost",
        "ip6-loopback",
        "metadata.google.internal",
        "metadata",
        "169.254.169.254",
    }
)

BLOCKED_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".exe",
        ".msi",
        ".bat",
        ".cmd",
        ".ps1",
        ".sh",
        ".bash",
        ".dll",
        ".so",
        ".dylib",
        ".apk",
        ".jar",
        ".js",
        ".mjs",
        ".php",
        ".py",
        ".rb",
        ".pl",
        ".html",
        ".htm",
        ".svg",
        ".xml",
        ".zip",
        ".rar",
        ".7z",
    }
)


def _host_matches_suffix(host: str, suffix: str) -> bool:
    return host == suffix or host.endswith(f".{suffix}")


def is_ip_public_and_safe(ip_str: str) -> bool:
    """Reject loopback, private LAN, link-local (169.254/16), multicast, and reserved IPs."""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def verify_dns_is_public(host: str) -> list[str]:
    """Resolve hostname via DNS and fail closed if any address is non-public."""
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"DNS lookup failed for host '{host}': {exc}") from exc

    ips: list[str] = []
    for info in infos:
        sockaddr = info[4]
        ip_str = sockaddr[0]
        if not is_ip_public_and_safe(ip_str):
            raise ValueError(f"Blocked unsafe or private network IP destination ({ip_str}) for '{host}'.")
        if ip_str not in ips:
            ips.append(ip_str)

    if not ips:
        raise ValueError(f"No public IP addresses resolved for '{host}'.")
    return ips


def validate_external_media_url(
    raw_url: str,
    *,
    require_api_host: bool = False,
    resolve_dns: bool = True,
) -> str:
    """
    Strictly validate an external URL before querying or downloading:
    - Requires HTTPS without embedded userinfo or non-443 ports
    - Rejects streaming platforms (YouTube/Spotify/etc.), localhost, raw IPs, private DNS IPs
    - Enforces approved provider host allowlist
    - Rejects executable/HTML/SVG file paths
    """
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise ValueError("Empty URL rejected.")
    parsed = urlparse(cleaned)

    if parsed.scheme.lower() != "https":
        raise ValueError(f"Unsafe URL scheme '{parsed.scheme}'; only HTTPS is allowed.")
    if parsed.username or parsed.password:
        raise ValueError("URL credentials are not permitted.")
    if parsed.port not in (None, 443):
        raise ValueError(f"Non-HTTPS port {parsed.port} rejected.")

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("Missing hostname in URL.")
    if host in BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError(f"Blocked internal/metadata hostname '{host}'.")

    # Reject literal IPs outright (SSRF protection)
    try:
        ipaddress.ip_address(host)
        raise ValueError("Direct IP address URLs are not permitted.")
    except ValueError as exc:
        if "Direct IP" in str(exc):
            raise

    for blocked in BLOCKED_STREAMING_DOMAINS:
        if _host_matches_suffix(host, blocked):
            raise ValueError(f"Blocked unauthorized streaming platform host '{host}'.")

    if require_api_host:
        if host not in APPROVED_API_HOSTS:
            raise ValueError(f"Host '{host}' is not an approved API endpoint.")
    else:
        if not any(_host_matches_suffix(host, suffix) for suffix in APPROVED_MEDIA_HOST_SUFFIXES):
            raise ValueError(f"Download host '{host}' is outside the approved provider allowlist.")

    if not require_api_host:
        ext = PurePosixPath(parsed.path or "").suffix.lower()
        if ext in BLOCKED_EXTENSIONS:
            raise ValueError(f"Blocked unsafe remote file extension '{ext}'.")

    if resolve_dns:
        verify_dns_is_public(host)

    return cleaned
