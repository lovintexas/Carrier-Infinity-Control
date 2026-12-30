import asyncio
import base64
import tempfile
import time
import unittest
from enum import Enum
from types import SimpleNamespace
from core import *
from runtime import Runtime,Peer

def entity(kind,name,key,**kwargs):
    return type(kind,(),{})()
def info(kind,name,key,**kwargs):
    e=entity(kind,name,key)
    e.__dict__.update(name=name,key=key,device_id=0,object_id=name.lower().replace(" ","_"),disabled_by_default=False,**kwargs)
    return e
class Mode(Enum):
    OFF=0;HEAT_COOL=1;COOL=2;HEAT=3;IDLE=4;HOME=5;AWAY=6;SLEEP=7
def fixture():
    data=[
      (info("BinarySensorInfo","Bus Status",1),True),
      (info("ClimateInfo","Zone 1 Climate",2,supported_modes=[Mode.OFF,Mode.HEAT_COOL,Mode.HEAT,Mode.COOL],
        supported_presets=[Mode.HOME,Mode.AWAY,Mode.SLEEP],supported_custom_presets=["Per Schedule","Wake","Hold Indefinitely"],
        visual_min_temperature=4.4444,visual_max_temperature=37.2222),
        dict(current_temperature=21.21528,target_temperature_low=21.11111,target_temperature_high=24.44445,mode=Mode.HEAT,action=Mode.IDLE,custom_preset="Per Schedule")),
      (info("SensorInfo","Zone 1 Temperature",3,unit_of_measurement="°C"),21.25),
      (info("SensorInfo","Zone 1 Humidity",4,unit_of_measurement="%"),38),
      (info("SensorInfo","Airflow CFM",5,unit_of_measurement="ft³/min"),0),
      (info("SensorInfo","Compressor RPM",6,unit_of_measurement="RPM"),float("nan")),
      (info("SelectInfo","System Mode",7,options=["heat","cool","auto","off"]),"heat"),
      (info("SelectInfo","Zone 1 Fan Mode",8,options=["auto","low","med","high"]),"auto"),
      (info("NumberInfo","Zone 1 Hold Minutes",9,min_value=0,max_value=1425,step=15,unit_of_measurement="min"),0),
      (info("TextSensorInfo","Zone 1 Hold State",10),"Schedule"),
      (info("TextSensorInfo","Thermostat WiFi SSID",11),"private-network"),
      (info("CoverInfo","Zone 1 Damper",12),dict(position=1.0)),
      (info("TimeInfo","Zone 1 Hold Until",13),dict(hour=19,minute=15)),
      (info("ButtonInfo","Restart",14),None),
      (info("ButtonInfo","Safe Mode",15),None),
      (info("SwitchInfo","Zone 1 Away",16),False),
      (info("NumberInfo","Vacation Hours",17,min_value=0,max_value=8760,step=1,unit_of_measurement="h"),0),
      (info("SelectInfo","Displayed Zone",18,options=["1","2","3","4","5","6","7","8"]),"1"),
      (info("ButtonInfo","Sync Thermostat Clock",19),None),
    ]
    return [(e,SimpleNamespace(key=e.key,device_id=0,**(v if isinstance(v,dict) else {"state":v}))) for e,v in data]

class FakeAPI:
    instances=[]
    def __init__(self,host,port,**kw):
        self.host=host;self.kw=kw;self.data=fixture();self.calls=[];self.__class__.instances.append(self)
    async def connect(self,login,on_stop):self.on_stop=on_stop
    async def list_entities_services(self):return [e for e,_ in self.data],[]
    def subscribe_states(self,cb):
        self.cb=cb
        for _,s in self.data:cb(s)
    async def disconnect(self):pass
    def select_command(self,*x):self.calls.append(("select",x))
    def button_command(self,*x):self.calls.append(("button",x))
    def climate_command(self,*x,**kw):self.calls.append(("climate",x,kw))
    def time_command(self,*x,**kw):self.calls.append(("time",x,kw))
    def number_command(self,*x):self.calls.append(("number",x))
    def switch_command(self,*x):self.calls.append(("switch",x))

def wait_until(fn,timeout=5):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if fn():return
        time.sleep(.025)
    raise AssertionError("State not reached")

class CoreTests(unittest.TestCase):
    def test_conversion_and_missing(self):
        data={e.name:entity_info(e,s) for e,s in fixture()}
        self.assertEqual(data["Zone 1 Temperature"]["value"],70.25)
        self.assertEqual(data["Zone 1 Climate"]["value"]["heat"],70)
        self.assertEqual(data["Zone 1 Climate"]["value"]["cool"],76)
        self.assertEqual(data["Airflow CFM"]["value"],0)
        self.assertIsNone(data["Compressor RPM"]["value"])
        self.assertIsNone(data["Thermostat WiFi SSID"])
        self.assertIsNone(data["Safe Mode"])
        self.assertEqual(data["Zone 1 Damper"]["value"],100)
        self.assertEqual(data["Zone 1 Hold Until"]["value"],"19:15")
    def test_explicit_missing(self):
        e,s=fixture()[2];s.missing_state=True
        self.assertIsNone(status_value(e,s))
    def test_config_validation(self):
        raw={"name":"First","host":"192.168.1.2"}
        c=clean_config(raw,{})
        self.assertEqual(clean_config(raw,c)["id"],c["id"])
        for delta in ({"host":"8.8.8.8"},{"host":"127.0.0.1"},{"port":0},{"encrypted":True},{"sam_enabled":"true"}):
            with self.assertRaises(UserError):clean_config({**raw,**delta},{})
        key=base64.b64encode(b"x"*32).decode()
        c=clean_config({**raw,"encrypted":True,"key":key},{})
        self.assertNotIn("key",public_config(c))
        self.assertEqual(clean_config({**raw,"encrypted":True},c)["key"],key)
    def test_named_status_and_unknowns(self):
        self.assertEqual(hold("Hold until 5:30 PM"),2)
        self.assertEqual(hold("Hold - Permanent"),3)
        self.assertEqual(hold("Schedule"),1)
        self.assertEqual(encode(None,"temperature"),UNKNOWN)
        self.assertEqual(encode(False,"yesno"),1)
        self.assertEqual(encode(None,"yesno"),0)
        self.assertEqual(group_values([("a","A","number"),("b","B","number")],lambda k:0 if k=="a" else None,True),{"GV1":0,"GV2":UNKNOWN,"ST":2})

class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.writes=[];FakeAPI.instances=[]
        self.rt=Runtime(self.tmp.name,api_factory=FakeAPI,report_fn=lambda h,p:{"rx":123,"crc":0},write_fn=lambda *x:self.writes.append(x))
        self.rt.start();self.addCleanup(self.rt.stop)
        self.sid=self.rt.save_system({"name":"First","host":"192.168.11.39"})["system"]["id"]
        wait_until(lambda:self.rt.status()["systems"][0]["bus"])
    def state(self):return self.rt.status()["systems"][0]
    def cmd(self,a,v=None,**x):return self.rt.submit("command",{"id":self.sid,"action":a,"value":v,**x})
    def test_discovery_and_diagnostics(self):
        s=self.state()
        self.assertEqual(s["zones"],[1]);self.assertEqual(s["counters"]["crc"],0)
        self.assertIn("indoor",s["known"]["groups"]);self.assertNotIn("refrigerant",s["known"]["groups"])
        self.assertNotIn("private-network",str(s))
    def test_commands_validate_no_optimistic_state(self):
        self.assertTrue(self.cmd("heat",69)["ok"])
        self.assertEqual(self.writes[-1],("192.168.11.39",23,"Z1HTSP!69"))
        self.assertEqual(self.state()["entities"]["Zone 1 Climate"]["value"]["heat"],70)
        for a,v,x in [("heat",80,{}),("cool",65,{}),("heat",70.5,{}),("hold",14,{}),("heat",69,{"zone":2}),("restart_bridge",None,{})]:
            with self.assertRaises(UserError):self.cmd(a,v,**x)
        self.cmd("schedule");self.assertEqual(self.writes[-1][-1],"Z1HOLD!off")
        self.cmd("hold",120);self.assertEqual(self.writes[-1][-1],"Z1HOLD!120")
        self.cmd("fan","med");self.assertEqual(FakeAPI.instances[0].calls[-1],("select",(8,"med")))
        self.cmd("hold_until","19:15");self.assertEqual(FakeAPI.instances[0].calls[-1][2]["hour"],19)
        self.cmd("restart_bridge",confirm=True);self.assertEqual(FakeAPI.instances[0].calls[-1],("button",(14,)))
    def test_multiple_systems_disable_persist(self):
        a=self.rt.save_system({"name":"Second","host":"192.168.11.40"})
        wait_until(lambda:len(self.rt.status()["systems"])==2 and self.rt.status()["systems"][1]["bus"])
        with self.assertRaises(UserError):self.rt.save_system({"name":"Duplicate","host":"192.168.11.40"})
        self.rt.save_system({"id":self.sid,"name":"First","host":"192.168.11.39","enabled":False})
        self.assertFalse(self.state()["bus"])
        self.assertEqual(self.state()["known"]["zones"],[1])
        with self.assertRaises(UserError):self.cmd("heat",69)
        self.assertEqual(Runtime(self.tmp.name).config[1]["id"],a["system"]["id"])
    def test_bus_loss_invalidates_states(self):
        api=FakeAPI.instances[0]
        self.rt.loop.call_soon_threadsafe(api.cb,SimpleNamespace(key=1,device_id=0,state=False))
        wait_until(lambda:not self.state()["bus"])
        self.assertIsNone(self.state()["entities"]["Zone 1 Temperature"]["value"])
        with self.assertRaises(UserError):self.cmd("heat",69)
    def test_native_fallback(self):
        self.rt.save_system({"id":self.sid,"name":"First","host":"192.168.11.39","sam_enabled":False})
        wait_until(lambda:len(FakeAPI.instances)>1 and self.state()["bus"])
        self.cmd("heat",69)
        self.assertEqual(FakeAPI.instances[-1].calls[-1][0],"climate")
        self.assertAlmostEqual(FakeAPI.instances[-1].calls[-1][2]["target_temperature_low"],(69-32)/1.8)
        self.assertEqual(self.writes,[])
