"""Stable IoX node addresses, capability-aware diagnostics and no optimistic writes."""
import re
import time
import udi_interface
from core import (GROUPS,ADVANCED_GROUPS,MODES,FANS,ACTIONS,PRESETS,UNKNOWN,YESNO,
                  stable_address,boolean,choice,hold,encode,group_values)
from profile_schema import DRIVERS,COMMANDS,NODE_IDS,driver_uom,default

def safe_name(value):
    return re.sub(r"[^A-Za-z0-9 _.()-]","",str(value)).strip()[:64] or "Carrier"

def command_value(command):
    return float(command["value"])

class ManagedNode(udi_interface.Node):
    def __init__(self,poly,address,name,runtime,sid=None,zone=None,primary="controller"):
        self.authoritative={}
        super().__init__(poly,primary,address,name)
        self.runtime=runtime
        self.sid=sid
        self.zone=zone
        self.hint=[1,12,1,0] if zone is not None else [0,0,0,0]

    def updateDrivers(self,drivers):
        super().updateDrivers(drivers)
        allowed={d["driver"] for d in type(self).drivers}
        self.drivers=[d for d in self.drivers if d["driver"] in allowed]
        current={d["driver"]:d for d in self.drivers}
        for d in type(self).drivers:
            if d["driver"] not in current:
                item=dict(d);self.drivers.append(item);current[d["driver"]]=item
            current[d["driver"]]["uom"]=d["uom"]
        for key,value in self.authoritative.items():
            if key in current: current[key]["value"]=value

    def values(self,values,force=False):
        uoms={d["driver"]:d["uom"] for d in type(self).drivers}
        for k,v in values.items():
            if force or self.authoritative.get(k)!=v:
                self.authoritative[k]=v
                self.setDriver(k,v,uom=uoms[k],force=force)

    def query(self,command=None):
        self.runtime.request_refresh()
        self.reportDrivers()

    def send(self,action,value=None):
        try:
            self.runtime.submit("command",{"id":self.sid,"zone":self.zone or 1,
                                "action":action,"value":value},wait=False)
        except Exception as exc:
            udi_interface.LOGGER.warning("Carrier command not queued (%s)",type(exc).__name__)

    def command(self,cmd,command):
        if cmd in ("QUERY","REFRESH"): return self.query(command)
        simple={"PERMANENT":("permanent",None),"SCHEDULE":("schedule",None),
                "AWAY_ON":("away",True),"AWAY_OFF":("away",False)}
        if cmd in simple: return self.send(*simple[cmd])
        try:
            v=command_value(command)
            if cmd=="SET_MODE": self.send("mode",MODES[int(v)].lower())
            elif cmd=="SET_FAN": self.send("fan",{1:"auto",2:"low",3:"med",4:"high"}[int(v)])
            elif cmd=="CLISPH": self.send("heat",v)
            elif cmd=="CLISPC": self.send("cool",v)
            elif cmd=="CLIMD":
                if v!=int(v): raise ValueError
                self.send("mode",{0:"off",1:"heat",2:"cool",3:"auto"}[int(v)])
            elif cmd=="CLIFS":
                if v!=int(v): raise ValueError
                self.send("fan",{0:"auto",1:"low",3:"high",5:"med"}[int(v)])
            elif cmd=="SET_VACATION": self.send("vacation",v)
            elif cmd=="SET_DISPLAY": self.send("display_zone",int(v))
            elif cmd=="SET_HOLD": self.send("hold",v)
            elif cmd=="SET_PRESET": self.send("preset",PRESETS[int(v)])
            elif cmd=="SET_UNTIL":
                if v!=int(v) or not 0<=v<=1439: raise ValueError
                self.send("hold_until",f"{int(v)//60:02}:{int(v)%60:02}")
        except (ValueError,TypeError,KeyError,OverflowError):
            udi_interface.LOGGER.warning("Invalid Carrier command parameter")

def handler(cmd):
    def run(self,command=None): self.command(cmd,command)
    return run

CLASSES={}
for kind,nid in NODE_IDS.items():
    CLASSES[kind]=type(nid,(ManagedNode,),{
       "id":nid,"drivers":[{"driver":d,"uom":driver_uom(e),"value":default(e)} for d,_,e in DRIVERS[kind]],
       "commands":{cmd:handler(cmd) for cmd in COMMANDS[kind]}})

def read(item,name):
    return item.get("entities",{}).get(name,{}).get("value")

def connection(s):
    if not s["config"]["enabled"]: return 3
    if s.get("connected"): return 1 if s.get("bus") else 2
    return 4 if s.get("error","").startswith("Connecting") else 0

def system_values(s):
    online=s.get("bus",False)
    val=lambda name: read(s,name) if online else None
    return {"ST":connection(s),"GV1":boolean(s.get("bus") if s.get("connected") else None),
            "GV2":choice(val("System Mode"),MODES),
            "GV3":encode(val("Outdoor Temperature"),"temperature"),
            "GV4":encode(read(s,"WiFi Signal") if s.get("connected") else None,"number"),
            "GV5":encode(val("Vacation Hours"),"number"),
            "GV6":encode(int(val("Displayed Zone")) if str(val("Displayed Zone")).isdigit() else None,"number"),
            "GV7":len(s.get("zones",[])) if online else 0,
            "GV8":s.get("command_result",0) if s.get("connected") else 0,
            "GV9":encode(val("Vacation Min Temp"),"temperature"),
            "GV10":encode(val("Vacation Max Temp"),"temperature")}

def zone_values(s,z):
    online=s.get("bus",False)
    val=lambda n:read(s,f"Zone {z} {n}") if online else None
    cl=val("Climate")
    cl=cl if isinstance(cl,dict) else {}
    state=cl.get("mode")
    if state=="HEAT_COOL": state="Auto"
    f=val("Fan Mode")
    if f=="med": f="Medium"
    temp=val("Temperature")
    if temp is None: temp=cl.get("temperature")
    stats={"ST":encode(temp,"temperature"),"CLIHUM":encode(val("Humidity"),"percent"),
           "CLISPH":encode(cl.get("heat"),"temperature"),
           "CLISPC":encode(cl.get("cool"),"temperature"),
           "CLIMD":{1:0,2:1,3:2,4:3}.get(choice(state,MODES),255),
           "CLIHCS":{1:0,2:0,3:1,4:2,5:3}.get(choice(cl.get("action"),ACTIONS),255),
           "CLIFS":{1:0,2:1,3:5,4:3}.get(choice(f,FANS),255),
           "GV6":choice(cl.get("action"),ACTIONS),
           "GV7":choice(f,FANS),"GV8":hold(val("Hold State")),"GV9":encode(val("Hold Minutes"),"number"),
           "GV10":boolean(val("Occupancy")),"GV11":boolean(val("Away")),
           "GV12":encode(val("Damper"),"percent"),"GV13":choice(cl.get("preset"),PRESETS)}
    end=val("Hold Until")
    stats["GV14"]=UNKNOWN
    if stats["GV8"]==2 and isinstance(end,str) and re.fullmatch(r"[0-9]{2}:[0-9]{2}",end):
        h,m=map(int,end.split(":"));stats["GV14"]=h*60+m
    # Main thermostat validity is defined by temperature and setpoints, not optional damper/occupancy.
    core=[stats[k] for k in ("ST","CLISPH","CLISPC")]
    stats["GV1"]=0 if all(x==UNKNOWN for x in core) else 1 if all(x!=UNKNOWN for x in core) else 2
    return stats

class NodePublisher:
    def __init__(self,poly,runtime):
        self.poly=poly
        self.runtime=runtime
        self.nodes={}
        self.controller=CLASSES["controller"](poly,"controller","Carrier Infinity Control",runtime)
        self.poly.addNode(self.controller,conn_status="ST")
        self.last_force=0

    def ensure(self,kind,name,sid,zone=None,primary="controller"):
        addr=stable_address("c",sid,kind,zone)
        if addr not in self.nodes:
            node=CLASSES[kind](self.poly,addr,safe_name(name),self.runtime,sid,zone,primary)
            # Explicit initial status and sentinel drivers for newly created nodes.
            for d in type(node).drivers:
                node.authoritative[d["driver"]]=d["value"]
                node.setDriver(d["driver"],d["value"],report=False,uom=d["uom"])
            self.poly.addNode(node,rename=True)
            self.nodes[addr]=node
            return node,True
        return self.nodes[addr],False

    def publish(self,snapshot):
        if hasattr(self.poly,"isConnected") and not self.poly.isConnected(): return
        now=time.monotonic();force=now-self.last_force>=60
        systems=snapshot["systems"]
        for s in systems:
            c=s["config"];sid=c["id"];name=c["name"]
            node,new=self.ensure("system",name,sid)
            node.values(system_values(s),force=force or new)
            for z in s["known"].get("zones",[]):
                child,new=self.ensure("zone",f"{name} - Zone {z}",sid,z)
                child.values(zone_values(s,z),force=force or new)
            for gid in s["known"].get("groups",[]):
                if gid not in GROUPS: continue
                label,fields=GROUPS[gid]
                child,new=self.ensure(gid,f"{name} - {label}",sid)
                online=s.get("connected",False) if gid=="diagnostics" else s.get("bus",False)
                if gid in ADVANCED_GROUPS and not c.get("publish_advanced"): online=False
                def rv(key):
                    return s.get("counters",{}).get(key[1:]) if key.startswith("$") else read(s,key)
                child.values(group_values(fields,rv,online),force=force or new)
        active=sum(bool(s.get("bus")) for s in systems)
        self.controller.values({"ST":1 if active else 0,"GV1":len(systems),"GV2":active},force=force)
        if force: self.last_force=now
