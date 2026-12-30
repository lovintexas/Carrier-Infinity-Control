"""Read-only, bounded ESP32 discovery and pre-save connectivity checks."""
import asyncio
import socket
import threading
import time

from core import UserError, ZONE_RE, clean_config, private_host

SERVICE = "_esphomelib._tcp.local."
MAX_SERVICES = 48
DISCOVERY_SECONDS = 3
RESOLUTION_SECONDS = 4


def _browse_records():
    """Collect local mDNS advertisements. Never scan IP ranges."""
    from zeroconf import IPVersion, ServiceBrowser, Zeroconf

    names = set()
    lock = threading.Lock()

    class Listener:
        def add_service(self, zc, service_type, name):
            with lock:
                if len(names) < MAX_SERVICES:
                    names.add(name)

        update_service = add_service

        def remove_service(self, zc, service_type, name):
            with lock:
                names.discard(name)

    zc = Zeroconf(ip_version=IPVersion.V4Only, unicast=True)
    browser = None
    try:
        browser = ServiceBrowser(zc, SERVICE, Listener())
        time.sleep(DISCOVERY_SECONDS)
        with lock:
            found = sorted(names, key=lambda n: (not _bridge_name(n), n))
        deadline = time.monotonic() + RESOLUTION_SECONDS
        records = []
        for name in found:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            info = zc.get_service_info(SERVICE, name,
                                       timeout=max(1, min(400, int(remaining * 1000))))
            if info is not None:
                records.append((name, info))
        return records
    finally:
        if browser is not None:
            browser.cancel()
        zc.close()


def _bridge_name(name):
    return str(name).lower().startswith(("carrier", "infinitesp", "bryant"))


def _txt(info, key):
    value = info.properties.get(key.encode(), b"")
    return value.decode("utf-8", errors="replace")[:100] if isinstance(value, bytes) else ""


def discover_bridges(runtime, browse=None):
    """Return suggestions, not automatically saved or trusted devices."""
    if browse is None:
        browse = _browse_records
    configured = {(s["config"]["host"], s["config"]["port"])
                  for s in runtime.status()["systems"]}
    devices = {}
    try:
        for service, info in browse():
            name = service.split(".", 1)[0]
            project = _txt(info, "project_name").lower()
            friendly = _txt(info, "friendly_name")
            if not (_bridge_name(name) or _bridge_name(friendly)
                    or "infinitesp" in project
                    or project == "lovintexas.carrier-infinity-bridge"):
                continue
            if type(info.port) is not int or not 1 <= info.port <= 65535:
                continue
            for addr in info.parsed_addresses():
                try:
                    host = private_host(addr)
                except UserError:
                    continue
                endpoint = host, info.port
                label = "".join(ch for ch in (friendly or name) if ch.isprintable()).strip()
                devices[endpoint] = {
                    "name": (label or "Carrier bridge")[:48],
                    "hostname": name[:63],
                    "host": host,
                    "port": info.port,
                    "configured": endpoint in configured,
                }
    except Exception as exc:
        logger = getattr(runtime, "log", None)
        if logger:
            logger.warning("ESP32 discovery unavailable (%s)", type(exc).__name__)
        return {"bridges": [], "unavailable": True}
    return {"bridges": sorted(devices.values(), key=lambda d: (d["configured"], d["name"], d["host"])),
            "unavailable": False}


def _tcp_probe(host, port):
    try:
        with socket.create_connection((host, port), timeout=2.5):
            return True
    except OSError:
        return False


async def _verify_api(config, factory=None):
    if factory is None:
        from aioesphomeapi import APIClient
        factory = APIClient
    kwargs = {"noise_psk": config["key"]} if config.get("key") else {}
    api = factory(config["host"], config["port"], **kwargs)
    try:
        await asyncio.wait_for(api.connect(login=True), 5)
        entities, _ = await asyncio.wait_for(api.list_entities_services(), 5)
        names = {getattr(e, "name", "") for e in entities}
        return "Bus Status" in names and any(
            ZONE_RE.fullmatch(n) and n.endswith(" Climate") for n in names)
    finally:
        try:
            await asyncio.wait_for(api.disconnect(), 2)
        except Exception:
            pass


def test_bridge(runtime, body, probe=None, api_factory=None):
    """Validate the proposed config; do not persist it or send HVAC commands."""
    if probe is None:
        probe = _tcp_probe
    sid = body.get("id")
    with runtime.lock:
        existing = next((dict(c) for c in runtime.config if c["id"] == sid), {})
    if sid and not existing:
        raise UserError("Unknown system.")
    c = clean_config({**body, "name": body.get("name") or "ESP32 bridge"}, existing)
    host, port, sam_port = c["host"], c["port"], c["sam_port"]
    api_tcp = probe(host, port)
    sam_tcp = probe(host, sam_port) if c["sam_enabled"] else None
    api_ok = False
    message = []
    if not api_tcp:
        message.append(
            f"Connection failed to {host}, TCP {port}. Confirm the ESP32 is powered "
            "on and connected to Wi-Fi, and that eisy or Polisy can reach the ESP32. "
            "If they are separated by a firewall, allow this TCP port from eisy or Polisy."
        )
    else:
        try:
            api_ok = asyncio.run(_verify_api(c, api_factory))
            if api_ok:
                message.append(f"ESPHome API connected at {host}:{port}. Compatible InfinitESP entities detected.")
            else:
                message.append("The ESPHome API responded, but the expected InfinitESP entities were not found. "
                               "Check the IP address and firmware.")
        except Exception as exc:
            kind = type(exc).__name__.lower()
            if any(s in kind for s in ("encrypt", "auth", "noise", "password")):
                message.append("The ESP32 is reachable, but ESPHome authentication failed. "
                               "Confirm the API encryption setting and encryption key.")
            else:
                message.append(f"TCP {port} responds, but the ESPHome API connection failed. "
                               "Check that this is the correct ESP32 and verify its API encryption settings.")
    if sam_tcp is True:
        message.append(f"SAM TCP port {sam_port} is reachable.")
    elif sam_tcp is False:
        message.append(f"SAM TCP port {sam_port} is not reachable. Confirm SAM ASCII is enabled "
                       "in the firmware and, if needed, allow this port from eisy or Polisy.")
    if api_ok:
        message.append(f"Your ESP32 is at {host}. Please configure your router to reserve this IP address.")
        message.append("This test verifies network connectivity, not the HVAC bus. Save the system to monitor bus status.")
    status = "ok" if api_ok and sam_tcp is not False else "partial" if api_ok else "failed"
    return {"status": status, "host": host, "api_tcp": api_tcp, "api_ok": api_ok,
            "sam_tcp": sam_tcp, "messages": message}
