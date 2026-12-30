import socketserver
import threading
import unittest
from native import report,sam_write
from core import UserError
class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        cmd=self.rfile.readline().strip()
        self.wfile.write(b"InfinitESP\r\n")
        if cmd==b"REPORT?":
            self.wfile.write(b'{"rx":50,"tx":0,"crc":0,"dev":[{"serial":"private"}],"regs":[1]}\r\n')
        elif cmd==b"Z1HTSP!69":self.wfile.write(b"Z1HTSP: ACK\r\n")
        else:self.wfile.write(b"Z1HTSP: NAK VAL\r\n")
class NativeTests(unittest.TestCase):
    def test_counters_and_ack(self):
        with socketserver.TCPServer(("127.0.0.1",0),Handler) as server:
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            try:
                host,port=server.server_address
                self.assertEqual(report(host,port),{"rx":50,"tx":0,"crc":0})
                self.assertTrue(sam_write(host,port,"Z1HTSP!69"))
                with self.assertRaises(UserError):sam_write(host,port,"Z1HTSP!100")
            finally:server.shutdown();t.join(2)
