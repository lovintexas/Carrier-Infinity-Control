import tempfile
import unittest
import json
import ssl
import http.client
from unittest.mock import patch
from web_security import WebAuth
from carrier_web import start_web
from runtime import Runtime


class WebTests(unittest.TestCase):
    def test_https_setup_login_csrf_and_system_flow(self):
        with tempfile.TemporaryDirectory() as td:
            rt=Runtime(td)
            auth=WebAuth(td);code=auth.issue_setup_code();calls=[];restarts=[]
            srv,thread=start_web(rt,host="127.0.0.1",port=0,directory=td,auth=auth,
                                 on_setup_complete=lambda:calls.append(1),on_restart=lambda:restarts.append(1))
            rt.start()
            cookie="";csrf=""
            def req(path,body=None,headers=None):
                nonlocal cookie
                con=http.client.HTTPSConnection("127.0.0.1",srv.server_port,
                        context=ssl._create_unverified_context(),timeout=10)
                h={"Cookie":cookie}
                if body is not None:
                    h["Content-Type"]="application/json"
                h.update(headers or {})
                try:
                    con.request("GET" if body is None else "POST",path,
                                body=None if body is None else json.dumps(body),headers=h)
                    res=con.getresponse()
                    if res.getheader("Set-Cookie"):
                        cookie=res.getheader("Set-Cookie").split(";")[0]
                    result=res.read().decode()
                    return res.status,result
                finally:con.close()
            try:
                self.assertIn("Create web password",req("/")[1])
                self.assertNotIn(code,req("/")[1])
                self.assertEqual(req("/api/status")[0],401)
                self.assertEqual(req("/api/restart",{})[0],401)
                self.assertEqual(req("/api/discover",{})[0],401)
                self.assertEqual(req("/api/test-connection",{})[0],401)
                self.assertEqual(req("/api/request-code",{"email":"test@example.com"})[0],401)
                setup={"code":code,"password":"test-long-password","confirm":"test-long-password"}
                self.assertEqual(req("/api/setup",setup,{"Origin":"https://evil.example"})[0],403)
                self.assertEqual(req("/api/setup",{**setup,"code":"bad"})[0],400)
                self.assertEqual(req("/api/setup",setup)[0],200)
                self.assertEqual(calls,[1])
                self.assertEqual(req("/api/setup",setup)[0],400)
                self.assertIn("Sign in",req("/")[1])
                self.assertEqual(req("/api/login",{"username":"admin","password":"test-long-password"})[0],200)
                self.assertIn("System overview",req("/")[1])
                state=json.loads(req("/api/status")[1])
                self.assertTrue(state["restart_supported"])
                csrf=state["csrf"]
                h={"X-CSRF-Token":csrf}
                self.assertEqual(req("/api/discover",{})[0],403)
                self.assertEqual(req("/api/test-connection",{})[0],403)
                self.assertEqual(req("/api/discover",{},{**h,"Origin":"https://evil.example"})[0],403)
                self.assertIn("Discover ESP32 bridges",req("/")[1])
                with patch("carrier_web.discover_bridges",return_value={"bridges":[],"unavailable":False}) as discover:
                    self.assertEqual(req("/api/discover",{},h)[0],200)
                    discover.assert_called_once_with(rt)
                with patch("carrier_web.test_bridge",return_value={"status":"ok","messages":[]}) as test:
                    self.assertEqual(req("/api/test-connection",{"host":"192.168.9.10"},h)[0],200)
                    test.assert_called_once_with(rt,{"host":"192.168.9.10"})
                self.assertEqual(req("/api/restart",{})[0],403)
                self.assertEqual(req("/api/restart",{},{**h,"Origin":"https://evil.example"})[0],403)
                self.assertEqual(restarts,[])
                self.assertEqual(req("/api/restart",{},h)[0],202)
                self.assertEqual(req("/api/restart",{},h)[0],429)
                self.assertEqual(restarts,[1])
                payload={"name":"Test","host":"192.168.9.10","enabled":False}
                self.assertEqual(req("/api/save",payload)[0],403)
                self.assertEqual(req("/api/save",payload,{**h,"Origin":"https://evil.example"})[0],403)
                self.assertEqual(req("/api/save",payload,h)[0],200)
                self.assertEqual(req("/api/save",payload,h)[0],400)
                state=json.loads(req("/api/status")[1])
                self.assertEqual(state["systems"][0]["config"]["name"],"Test")
                self.assertNotIn("key",state["systems"][0]["config"])
                self.assertEqual(req("/api/command",{"id":state["systems"][0]["config"]["id"],"action":"heat","value":70},h)[0],400)
                self.assertEqual(req("/api/logout",{},h)[0],200)
                self.assertEqual(req("/api/status")[0],401)
            finally:
                rt.stop();srv.shutdown();srv.server_close();thread.join(2)
