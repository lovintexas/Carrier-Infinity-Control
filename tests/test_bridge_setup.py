import asyncio
import base64
import threading
import unittest
from types import SimpleNamespace

from bridge_setup import discover_bridges, test_bridge
from core import UserError


class FakeRuntime:
    def __init__(self):
        self.config = []
        self.lock = threading.RLock()

    def status(self):
        return {"systems": [{"config": c} for c in self.config]}


class FakeInfo:
    def __init__(self, addresses, project="", friendly="", port=6053):
        self.addresses = addresses
        self.port = port
        self.properties = {b"project_name": project.encode(), b"friendly_name": friendly.encode()}

    def parsed_addresses(self):
        return self.addresses


class FakeAPI:
    calls = []
    names = ["Bus Status", "Zone 1 Climate"]
    error = None

    def __init__(self, host, port, **kwargs):
        self.calls.append(("create", host, port, kwargs))

    async def connect(self, login=True):
        self.calls.append(("connect", login))
        if self.error:
            raise self.error

    async def list_entities_services(self):
        self.calls.append(("list",))
        return [SimpleNamespace(name=n) for n in self.names], []

    async def disconnect(self):
        self.calls.append(("disconnect",))


class InvalidEncryptionKeyAPIError(Exception):
    pass


class BridgeSetupTests(unittest.TestCase):
    def setUp(self):
        self.runtime = FakeRuntime()
        self.body = {"host": "192.168.11.39"}
        FakeAPI.calls = []
        FakeAPI.names = ["Bus Status", "Zone 1 Climate"]
        FakeAPI.error = None

    def test_discovery_filters_and_deduplicates(self):
        self.runtime.config = [{"host": "192.168.11.39", "port": 6053}]
        records = [
            ("carrier-1._esphomelib._tcp.local.", FakeInfo(
                ["192.168.11.39", "8.8.8.8", "fe80::1"])),
            ("carrier-1-duplicate._esphomelib._tcp.local.", FakeInfo(["192.168.11.39"])),
            ("new-board._esphomelib._tcp.local.", FakeInfo(
                ["10.0.0.4"], project="lovintexas.carrier-infinity-bridge")),
            ("living-room-light._esphomelib._tcp.local.", FakeInfo(["10.0.0.5"])),
        ]
        result = discover_bridges(self.runtime, lambda: records)
        self.assertFalse(result["unavailable"])
        self.assertEqual({d["host"] for d in result["bridges"]}, {"10.0.0.4", "192.168.11.39"})
        self.assertTrue(next(d for d in result["bridges"] if d["host"] == "192.168.11.39")["configured"])
        self.assertEqual(len(self.runtime.config), 1)

    def test_discovery_avoids_mdns_port_conflict(self):
        import sys
        from unittest.mock import Mock, patch
        from bridge_setup import _browse_records

        zc = Mock()
        browser = Mock()
        module = SimpleNamespace(
            IPVersion=SimpleNamespace(V4Only=4),
            Zeroconf=Mock(return_value=zc),
            ServiceBrowser=Mock(return_value=browser),
        )
        with patch.dict(sys.modules, {"zeroconf": module}), patch("bridge_setup.time.sleep"):
            self.assertEqual(_browse_records(), [])
        module.Zeroconf.assert_called_once_with(ip_version=4, unicast=True)
        browser.cancel.assert_called_once()
        zc.close.assert_called_once()

    def test_discovery_unavailable(self):
        def unavailable():
            raise OSError("do not expose details")
        self.assertEqual(discover_bridges(self.runtime, unavailable),
                         {"bridges": [], "unavailable": True})

    def test_success_and_reservation(self):
        r = test_bridge(self.runtime, self.body, lambda *_: True, FakeAPI)
        self.assertEqual(r["status"], "ok")
        self.assertTrue(r["api_ok"])
        self.assertTrue(r["sam_tcp"])
        self.assertIn("reserve this IP address", " ".join(r["messages"]))
        self.assertEqual([c[0] for c in FakeAPI.calls], ["create", "connect", "list", "disconnect"])
        self.assertFalse(self.runtime.config)

    def test_unreachable_api_and_sam(self):
        r = test_bridge(self.runtime, self.body, lambda *_: False, FakeAPI)
        self.assertEqual(r["status"], "failed")
        self.assertIn("firewall", " ".join(r["messages"]))
        self.assertEqual(FakeAPI.calls, [])

    def test_partial_sam_or_disabled(self):
        r = test_bridge(self.runtime, self.body, lambda _, p: p == 6053, FakeAPI)
        self.assertEqual(r["status"], "partial")
        self.assertFalse(r["sam_tcp"])
        r = test_bridge(self.runtime, {**self.body, "sam_enabled": False},
                        lambda *_: True, FakeAPI)
        self.assertEqual(r["status"], "ok")
        self.assertIsNone(r["sam_tcp"])

    def test_wrong_device_or_wrong_key(self):
        FakeAPI.names = ["Light"]
        r = test_bridge(self.runtime, self.body, lambda *_: True, FakeAPI)
        self.assertFalse(r["api_ok"])
        self.assertIn("expected InfinitESP", " ".join(r["messages"]))
        FakeAPI.error = InvalidEncryptionKeyAPIError("private details")
        r = test_bridge(self.runtime, self.body, lambda *_: True, FakeAPI)
        self.assertIn("authentication failed", " ".join(r["messages"]))
        self.assertNotIn("private details", str(r))

    def test_saved_encryption_key_not_exposed(self):
        key = base64.b64encode(b"a" * 32).decode()
        self.runtime.config = [{"id": "existing", "key": key}]
        r = test_bridge(self.runtime, {**self.body, "id": "existing", "encrypted": True},
                        lambda *_: True, FakeAPI)
        self.assertNotIn(key, str(r))
        self.assertEqual(FakeAPI.calls[0][3]["noise_psk"], key)

    def test_public_host_rejected(self):
        with self.assertRaises(UserError):
            test_bridge(self.runtime, {"host": "8.8.8.8"}, lambda *_: True, FakeAPI)
        self.assertFalse(FakeAPI.calls)
