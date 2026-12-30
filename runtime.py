"""One persistent ESPHome subscription per configured system; bounded reconnect and commands."""
import asyncio
import concurrent.futures
import copy
import logging
import re
import threading
import time
from pathlib import Path
from core import (VERSION, GROUPS, ADVANCED_GROUPS, MAX_SYSTEMS, UserError, ZONE_RE,
                  atomic_json, read_json, public_config, clean_config, numeric, entity_info)
from native import report, sam_write

class Peer:
    def __init__(self,c):
        self.config=dict(c)
        self.client=None
        self.metadata={}
        self.states={}
        self.connected=False
        self.error="Connecting"
        self.counters={}
        self.last_report=None
        self.last_update=None
        self.command_lock=asyncio.Lock()
        self.last_command=None
        self.command_result=0
        self.task=None

    def read(self,name):
        e=self.metadata.get(name)
        if e is None: return None
        info=entity_info(e,self.states.get((e.device_id,e.key)))
        return info["value"] if info else None

    @property
    def bus(self):
        return self.connected and self.read("Bus Status") is True

    def snapshot(self):
        items={}
        for name,e in self.metadata.items():
            info=entity_info(e,self.states.get((e.device_id,e.key)))
            if info:
                # A transport disconnect invalidates all readings. A down HVAC
                # bus invalidates equipment data, not bridge WiFi/version/buttons.
                if not self.connected or (not self.bus and name not in
                        ("Bus Status","WiFi Signal","InfinitESP Version","Restart","Sync Thermostat Clock")):
                    info["value"]=None
                items[name]=info
        z=sorted(int(m.group(1)) for name in items if (m:=ZONE_RE.fullmatch(name)) and m.group(2)=="Climate")
        return dict(config=public_config(self.config),connected=self.connected,bus=bool(self.bus),
                    error=self.error,last_update=self.last_update,entities=items,zones=z,
                    counters=dict(self.counters) if self.last_report and time.time()-self.last_report<180 else {},
                    report_time=self.last_report,last_command=self.last_command,
                    command_result=self.command_result)

class Runtime:
    def __init__(self,directory,logger=None,api_factory=None,report_fn=report,write_fn=sam_write):
        self.directory=Path(directory)
        self.directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.log=logger or logging.getLogger(__name__)
        self.lock=threading.RLock()
        self.config=read_json(self.directory/"systems.json",[])
        if not isinstance(self.config,list):
            raise ValueError("Invalid systems configuration")
        self.known=read_json(self.directory/"inventory.json",{})
        self.snapshot_data={}
        self.publisher=None
        self.loop=None
        self.thread=None
        self.stopping=threading.Event()
        self.ready=threading.Event()
        self.peers={}
        self.api_factory=api_factory
        self.report_fn=report_fn
        self.write_fn=write_fn
        self.refresh_event=None

    def start(self):
        if self.thread is not None: return
        self.thread=threading.Thread(target=self._run,name="CarrierAsync",daemon=True)
        self.thread.start()
        self.ready.wait(5)

    def _run(self):
        try:
            asyncio.run(self._run_async())
        except Exception as exc:
            self.log.error("Carrier worker exited (%s)",type(exc).__name__)

    def stop(self):
        self.stopping.set()
        self.request_refresh()
        if self.thread is not None:
            self.thread.join(timeout=5)

    def save_system(self,body):
        with self.lock:
            sid=body.get("id")
            existing=next((c for c in self.config if c["id"]==sid),None)
            if sid and existing is None: raise UserError("Unknown system.")
            if existing is None and len(self.config)>=MAX_SYSTEMS:
                raise UserError("Maximum number of configured systems reached.")
            c=clean_config(body,existing or {})
            if any(x["id"]!=c["id"] and x["host"]==c["host"] and x["port"]==c["port"] for x in self.config):
                raise UserError("That ESP32 is already configured.")
            nxt=[c if x["id"]==c["id"] else x for x in self.config]
            if existing is None: nxt.append(c)
            atomic_json(self.directory/"systems.json",nxt)
            self.config=nxt
            # Immediately invalidate stale data for an address/config edit.
            self.snapshot_data.pop(c["id"],None)
        self.request_refresh()
        return {"ok":True,"system":public_config(c)}

    def request_refresh(self):
        if self.loop and self.refresh_event:
            try: self.loop.call_soon_threadsafe(self.refresh_event.set)
            except RuntimeError: pass

    def status(self):
        with self.lock:
            systems=[]
            for c in self.config:
                x=self.snapshot_data.get(c["id"],{})
                systems.append({**copy.deepcopy(x),"config":public_config(c),
                                "connected":bool(c["enabled"] and x.get("connected")),
                                "bus":bool(c["enabled"] and x.get("bus")),
                                "entities":copy.deepcopy(x.get("entities",{})) if c["enabled"] else {},
                                "zones":list(x.get("zones",[])),
                                "known":copy.deepcopy(self.known.get(c["id"],{"groups":[],"zones":[]}))})
            return {"version":VERSION,"systems":systems,"worker":bool(self.thread and self.thread.is_alive())}

    async def _run_async(self):
        self.loop=asyncio.get_running_loop()
        self.refresh_event=asyncio.Event()
        self.ready.set()
        try:
            while not self.stopping.is_set():
                with self.lock: wanted={c["id"]:dict(c) for c in self.config if c["enabled"]}
                for sid,p in list(self.peers.items()):
                    if sid not in wanted or p.config!=wanted[sid]:
                        p.task.cancel()
                        await asyncio.gather(p.task,return_exceptions=True)
                        del self.peers[sid]
                for sid,c in wanted.items():
                    if sid not in self.peers:
                        p=Peer(c)
                        self.peers[sid]=p
                        p.task=asyncio.create_task(self._peer_loop(p))
                    self._store(self.peers[sid])
                try: await asyncio.wait_for(self.refresh_event.wait(),timeout=1.5)
                except TimeoutError: pass
                self.refresh_event.clear()
        finally:
            for p in self.peers.values(): p.task.cancel()
            await asyncio.gather(*(p.task for p in self.peers.values()),return_exceptions=True)
            self.peers.clear()
            self.loop=None

    def _store(self,p):
        snap=p.snapshot()
        with self.lock:
            sid=p.config["id"]
            # Ignore a superseded worker.
            if not any(c==p.config for c in self.config):
                return
            self.snapshot_data[sid]=snap
            known=self.known.get(sid,{"groups":[],"zones":[]})
            groups=set(known["groups"])
            zones=set(known["zones"])
            vals=snap["entities"]
            if snap["bus"]:
                zones.update(snap["zones"])
                for gid,(_,fields) in GROUPS.items():
                    if gid in ADVANCED_GROUPS and not p.config.get("publish_advanced"): continue
                    if any((snap["counters"].get(key[1:]) if key.startswith("$") else vals.get(key,{}).get("value")) is not None for key,_,_ in fields):
                        groups.add(gid)
            changed={"groups":sorted(groups),"zones":sorted(zones)}
            if changed!=known:
                self.known[sid]=changed
                try: atomic_json(self.directory/"inventory.json",self.known)
                except OSError: self.log.warning("Unable to save Carrier node inventory")

    async def _peer_loop(self,p):
        backoff=3
        c=p.config
        while not self.stopping.is_set():
            api=None
            stopped=asyncio.Event()
            p.metadata={}
            p.states={}
            p.counters={}
            p.last_report=None
            p.connected=False
            p.error="Connecting"
            try:
                factory=self.api_factory
                if factory is None:
                    from aioesphomeapi import APIClient
                    factory=APIClient
                kwargs={"noise_psk":c["key"]} if c.get("key") else {}
                api=factory(c["host"],c["port"],**kwargs)
                p.client=api
                async def on_stop(expected):
                    p.connected=False
                    stopped.set()
                await asyncio.wait_for(api.connect(login=True,on_stop=on_stop),15)
                entities,_=await asyncio.wait_for(api.list_entities_services(),18)
                for e in entities:
                    info=entity_info(e,None)
                    if info:
                        if info["name"] in p.metadata:
                            raise UserError("Duplicate entity identity on the ESP32.")
                        p.metadata[info["name"]]=e
                if "Bus Status" not in p.metadata or not any(x.endswith(" Climate") for x in p.metadata):
                    raise UserError("Not an InfinitESP-compatible device.")
                by_key={(e.device_id,e.key):n for n,e in p.metadata.items()}
                def callback(s):
                    key=(getattr(s,"device_id",0),s.key)
                    if key in by_key:
                        p.states[key]=s
                        p.last_update=time.time()
                api.subscribe_states(callback)
                p.connected=True
                p.error=""
                backoff=3
                next_report=0
                while not stopped.is_set() and not self.stopping.is_set():
                    if c.get("sam_enabled") and time.monotonic()>=next_report:
                        next_report=time.monotonic()+60
                        try:
                            async with p.command_lock:
                                p.counters=await asyncio.to_thread(self.report_fn,c["host"],c["sam_port"])
                                p.last_report=time.time()
                        except Exception:
                            p.counters={}
                            p.last_report=None
                    try: await asyncio.wait_for(stopped.wait(),3)
                    except TimeoutError: pass
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                p.error="Connection or discovery failed ("+type(exc).__name__+")"
                self.log.warning("Carrier bridge connection failed (%s)",type(exc).__name__)
            finally:
                p.connected=False
                p.client=None
                if api:
                    try: await asyncio.wait_for(api.disconnect(),3)
                    except Exception: pass
                if p.error=="": p.error="Disconnected"
            await asyncio.sleep(backoff)
            backoff=min(backoff*2,60)

    def submit(self,op,body,wait=True):
        if op=="save":
            return self.save_system(body)
        if op!="command":
            raise UserError("Unknown operation.")
        if not self.loop or not self.thread or not self.thread.is_alive() or self.stopping.is_set():
            raise UserError("Controller is not running.")
        fut=asyncio.run_coroutine_threadsafe(self._command(body),self.loop)
        if not wait:
            def finished(f):
                try: f.result()
                except Exception as exc: self.log.warning("Carrier command failed (%s)",type(exc).__name__)
            fut.add_done_callback(finished)
            return {"ok":True,"message":"Queued; verify reported state."}
        try: return fut.result(timeout=24)
        except concurrent.futures.TimeoutError:
            # Do not retry a command with an uncertain result.
            fut.cancel()
            raise UserError("Command response timed out; check the thermostat before retrying.") from None

    async def _command(self,b):
        sid=b.get("id")
        if not isinstance(sid,str):
            raise UserError("Invalid system.")
        p=self.peers.get(sid)
        if not p or not p.connected:
            raise UserError("System is not connected.")
        with self.lock:
            if not any(c==p.config and c["enabled"] for c in self.config):
                raise UserError("System configuration changed. Wait for reconnect.")
        async with p.command_lock:
            with self.lock:
                if not any(c==p.config and c["enabled"] for c in self.config):
                    raise UserError("System configuration changed. Wait for reconnect.")
            if not p.connected or self.stopping.is_set():
                raise UserError("System is not connected.")
            p.command_result=0
            try:
                result=await self._dispatch(p,b)
                p.command_result=1
                p.last_command={"time":time.time(),"action":str(b.get("action"))[:32],
                                "message":result}
                self._store(p)
                return {"ok":True,"message":result}
            except Exception as exc:
                p.command_result=2
                p.last_command={"time":time.time(),"action":str(b.get("action"))[:32],
                                "message":str(exc) if isinstance(exc,UserError) else "Command failed"}
                self._store(p)
                if isinstance(exc,UserError): raise
                raise UserError("Command failed; verify the thermostat before retrying.") from None

    async def _dispatch(self,p,b):
        action=b.get("action")
        value=b.get("value")
        zone=b.get("zone",1)
        if type(zone) is not int or not 1<=zone<=8:
            raise UserError("Invalid zone.")
        z=f"Zone {zone}"
        prefix=f"Z{zone}"
        cl=p.metadata.get(z+" Climate")
        is_zone=action in ("heat","cool","fan","hold","schedule","permanent","away","preset","hold_until")
        if is_zone and (not cl or not p.bus or not isinstance(p.read(z+" Climate"),dict)):
            raise UserError("Zone data is unavailable.")
        if action!="restart_bridge" and not p.bus:
            raise UserError("Carrier bus data is unavailable.")
        if action=="restart_bridge":
            if b.get("confirm") is not True: raise UserError("Confirm the ESP32 restart.")
            e=p.metadata.get("Restart")
            if not e: raise UserError("Bridge restart is not supported.")
            p.client.button_command(e.key)
            return "ESP32 restart requested; wait for reconnection."
        if action=="sync_clock":
            if b.get("confirm") is not True: raise UserError("Confirm thermostat clock synchronization.")
            e=p.metadata.get("Sync Thermostat Clock")
            if not e: raise UserError("Clock synchronization is not supported.")
            p.client.button_command(e.key)
            return "Clock sync requested; check the clock sync result."
        cmd=None
        native=None
        if action in ("heat","cool"):
            if not numeric(value) or int(value)!=value or not 40<=value<=99:
                raise UserError("Enter a whole Fahrenheit setpoint (40–99°F).")
            val=int(value)
            info=entity_info(cl,None)
            if not info["min"]-.1<=val<=info["max"]+.1:
                raise UserError("Setpoint is outside the thermostat's supported range.")
            state=p.read(z+" Climate")
            other=state["cool" if action=="heat" else "heat"]
            if not numeric(other):
                raise UserError("Companion setpoint is unavailable; wait for thermostat data.")
            if ((action=="heat" and val>=other-.05) or (action=="cool" and val<=other+.05)):
                raise UserError("Heat and cool setpoints must not cross.")
            cmd=prefix+("HTSP!" if action=="heat" else "CLSP!")+str(val)
            native=lambda: p.client.climate_command(cl.key,**{("target_temperature_low" if action=="heat" else "target_temperature_high"):(val-32)/1.8})
        elif action=="mode":
            e=p.metadata.get("System Mode")
            if not e or value not in ("heat","cool","auto","off") or value not in e.options:
                raise UserError("Unsupported system mode.")
            cmd="MODE!"+value.upper()
            native=lambda: p.client.select_command(e.key,value)
        elif action=="fan":
            e=p.metadata.get(z+" Fan Mode")
            if not e or value not in ("auto","low","med","high") or value not in e.options:
                raise UserError("Unsupported fan mode.")
            cmd=prefix+"FAN!"+value.upper()
            native=lambda: p.client.select_command(e.key,value)
        elif action in ("hold","schedule","permanent"):
            e=p.metadata.get(z+" Hold Minutes")
            if action=="hold":
                if not e or not numeric(value) or int(value)!=value or not e.min_value<=value<=e.max_value or value%e.step!=0:
                    raise UserError("Hold duration must be a supported number of minutes (15-minute increments).")
                cmd=prefix+"HOLD!"+str(int(value))
                native=lambda: p.client.number_command(e.key,float(value))
            elif action=="schedule":
                cmd=prefix+"HOLD!off"
                if e: native=lambda: p.client.number_command(e.key,0)
            else:
                cmd=prefix+"HOLD!on"
                if "Hold Indefinitely" in cl.supported_custom_presets:
                    native=lambda: p.client.climate_command(cl.key,custom_preset="Hold Indefinitely")
        elif action=="away":
            e=p.metadata.get(z+" Away")
            if not e or type(value) is not bool: raise UserError("Unsupported Away setting.")
            cmd=prefix+"UNOCC!"+("on" if value else "off")
            native=lambda: p.client.switch_command(e.key,value)
        elif action=="vacation":
            e=p.metadata.get("Vacation Hours")
            if not e or not numeric(value) or int(value)!=value or not e.min_value<=value<=e.max_value:
                raise UserError("Vacation duration must be a whole supported number of hours.")
            cmd="VACHOURS!"+str(int(value))
            native=lambda: p.client.number_command(e.key,float(value))
        elif action=="display_zone":
            e=p.metadata.get("Displayed Zone")
            if not e or str(value) not in e.options or not p.metadata.get(f"Zone {value} Climate"):
                raise UserError("Select an available zone.")
            cmd="ZONE!"+str(value)
            native=lambda: p.client.select_command(e.key,str(value))
        elif action=="hold_until":
            e=p.metadata.get(z+" Hold Until")
            if not e or not isinstance(value,str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]",value):
                raise UserError("Enter a valid local hold end time.")
            h,m=map(int,value.split(":"))
            native=lambda: p.client.time_command(e.key,hour=h,minute=m,second=0)
        elif action=="preset":
            if not isinstance(value,str):
                raise UserError("Invalid preset.")
            if value in cl.supported_custom_presets:
                native=lambda: p.client.climate_command(cl.key,custom_preset=value)
            else:
                preset=next((x for x in cl.supported_presets if getattr(x,"name","").title()==value),None)
                if preset is None: raise UserError("Unsupported comfort preset.")
                native=lambda: p.client.climate_command(cl.key,preset=preset)
        else:
            raise UserError("Unsupported command.")
        if cmd and p.config.get("sam_enabled") and (action in ("heat","cool","schedule","permanent","hold") or native is None):
            await asyncio.to_thread(self.write_fn,p.config["host"],p.config["sam_port"],cmd)
        elif native:
            native()
        else:
            raise UserError("This operation requires the SAM interface.")
        return "Command sent; verify the thermostat's reported state."
