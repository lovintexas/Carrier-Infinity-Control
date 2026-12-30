import sys
import types
import copy
import logging
import unittest

class MockNode:
    def __init__(self,poly,primary,address,name):
        self.poly=poly;self.address=address;self.name=name;self.primary=primary
        self.drivers=copy.deepcopy(type(self).drivers)
    def setDriver(self,key,val,report=True,force=False,uom=None):
        d=next(d for d in self.drivers if d["driver"]==key)
        d["value"]=val
        if uom is not None:d["uom"]=uom
    def getDriver(self,key):
        return next(d["value"] for d in self.drivers if d["driver"]==key)
    def updateDrivers(self,drivers):self.drivers=copy.deepcopy(drivers)
    def reportDrivers(self):pass
mock=types.ModuleType("udi_interface");mock.Node=MockNode;mock.LOGGER=logging.getLogger("test")
sys.modules.setdefault("udi_interface",mock)
from nodes import NodePublisher,CLASSES,zone_values
from core import stable_address,UNKNOWN
from pathlib import Path
from xml.etree import ElementTree as ET
from test_runtime import fixture
from core import entity_info
class Poly:
    def __init__(self):self.nodes={}
    def addNode(self,node,**kw):self.nodes[node.address]=node
class RuntimeMock:
    def __init__(self):self.calls=[]
    def submit(self,*args,**kwargs):self.calls.append((args,kwargs))
    def request_refresh(self):pass
class NodesTests(unittest.TestCase):
    def test_node_values_and_commands(self):
        p=Poly();rt=RuntimeMock();pub=NodePublisher(p,rt)
        state={"config":{"id":"test","name":"Test","enabled":True,"publish_advanced":True},"connected":True,"bus":True,"zones":[1],"known":{"groups":["indoor"],"zones":[1]},"entities":{e.name:entity_info(e,s) for e,s in fixture() if entity_info(e,s)}}
        pub.publish({"systems":[state]})
        n=p.nodes[stable_address("c","test","zone",1)]
        self.assertEqual(n.getDriver("ST"),70.25)
        self.assertEqual(n.hint,[1,12,1,0])
        self.assertEqual(n.getDriver("CLIFS"),0)
        self.assertEqual(n.getDriver("GV7"),1)
        n.command("CLISPH",{"value":"69"})
        self.assertEqual(rt.calls[-1][0][1]["action"],"heat")
        n.command("CLIMD",{"value":"3"})
        self.assertEqual(rt.calls[-1][0][1]["value"],"auto")
        n.command("CLIFS",{"value":"5"})
        self.assertEqual(rt.calls[-1][0][1]["value"],"med")
        state["bus"]=False;pub.publish({"systems":[state]})
        self.assertEqual(n.getDriver("ST"),UNKNOWN)
        self.assertEqual(n.getDriver("GV1"),0)
        self.assertEqual(n.getDriver("CLIMD"),255)
        self.assertEqual(len(p.nodes),4)
        self.assertTrue(all(n.primary == 'controller' for n in p.nodes.values()))
    def test_profiles_match_node_classes(self):
        base=Path(__file__).resolve().parents[1]/"profile"
        defs=ET.parse(base/"nodedef/nodedefs.xml").getroot()
        editors={e.attrib["id"]:e.find("range") for e in ET.parse(base/"editor/editors.xml").getroot()}
        for cls in CLASSES.values():
            n=defs.find(f"./nodeDef[@id='{cls.id}']")
            self.assertIsNotNone(n)
            expected={s.attrib["id"]:int(editors[s.attrib["editor"]].attrib["uom"]) for s in n.findall("./sts/st")}
            self.assertEqual(expected,{d["driver"]:d["uom"] for d in cls.drivers})
            self.assertEqual({x.attrib["id"] for x in n.findall("./cmds/accepts/cmd")},set(cls.commands))
