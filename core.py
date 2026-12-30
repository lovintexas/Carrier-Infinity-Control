"""Local configuration, capability catalogue and state conversion."""
import base64
import hashlib
import ipaddress
import json
import math
import os
import re
import tempfile
import uuid
from pathlib import Path

VERSION = "0.1.2"
UNKNOWN = -9999
MAX_SYSTEMS = 12
MODES = {0:"Unknown",1:"Off",2:"Heat",3:"Cool",4:"Auto"}
FANS = {0:"Unknown",1:"Auto",2:"Low",3:"Medium",4:"High"}
ACTIONS = {0:"Unknown",1:"Off",2:"Idle",3:"Heating",4:"Cooling",5:"Fan",6:"Drying"}
HOLDS = {0:"Unknown",1:"Schedule",2:"Timed hold",3:"Permanent hold"}
HEAT_SOURCES = {0:"Unknown",1:"None",2:"Heat pump",3:"Electric",4:"Furnace"}
YESNO = {0:"Unknown",1:"No",2:"Yes"}
QUALITY = {0:"Unavailable",1:"Valid",2:"Partial"}
CONNECTION = {0:"Disconnected",1:"Connected",2:"Bus unavailable",3:"Disabled",4:"Connecting"}
COMMAND_RESULT = {0:"None",1:"Sent",2:"Rejected / failed",3:"Confirmed",4:"Unconfirmed"}
PRESETS = {0:"Unknown",1:"Per Schedule",2:"Home",3:"Away",4:"Sleep",5:"Wake",6:"Hold Timer",7:"Hold Indefinitely",8:"Vacation"}

class UserError(ValueError):
    """Safe user-facing error."""

def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)

def read_json(path, default):
    try:
        with Path(path).open(encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default

def stable_address(prefix,*parts):
    return prefix + hashlib.sha256(json.dumps(parts,separators=(",",":")).encode()).hexdigest()[:13]

def new_id():
    return uuid.uuid4().hex

def private_host(value):
    try:
        ip=ipaddress.IPv4Address(value)
    except (ValueError, TypeError):
        raise UserError("Enter the ESP32's private IPv4 address.") from None
    if not any(ip in ipaddress.ip_network(n) for n in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise UserError("Only private LAN IPv4 addresses are allowed.")
    return str(ip)

def noise_key(value):
    if not isinstance(value,str) or len(value)>64:
        raise UserError("Invalid ESPHome encryption key.")
    if not value:
        return ""
    try:
        if len(base64.b64decode(value,validate=True))!=32:
            raise ValueError
    except (ValueError, TypeError):
        raise UserError("The ESPHome encryption key must be a base64-encoded 32-byte key.") from None
    return value

def clean_config(raw, existing):
    """Validate one configuration edit, keeping its persistent identity and key."""
    if not isinstance(raw,dict):
        raise UserError("Invalid system configuration.")
    name=raw.get("name","")
    if not isinstance(name,str) or not 1<=len(name.strip())<=48 or any(ord(c)<32 for c in name):
        raise UserError("Enter a system name (1–48 characters).")
    host=private_host(raw.get("host",""))
    def port(field,default):
        p=raw.get(field,default)
        if type(p) is not int or not 1<=p<=65535:
            raise UserError("Port must be between 1 and 65535.")
        return p
    for key in ("enabled","sam_enabled","encrypted","publish_advanced"):
        if key in raw and type(raw[key]) is not bool:
            raise UserError("Invalid configuration option.")
    encrypted=raw.get("encrypted",bool(existing.get("key","")))
    key=noise_key(raw.get("key","") or existing.get("key","")) if encrypted else ""
    if encrypted and not key:
        raise UserError("Enter the ESPHome API encryption key.")
    return dict(id=existing.get("id") or new_id(),name=name.strip(),host=host,
                port=port("port",6053),sam_port=port("sam_port",23),
                enabled=raw.get("enabled",True),sam_enabled=raw.get("sam_enabled",True),
                publish_advanced=raw.get("publish_advanced",True),key=key)

def public_config(c):
    return {**{k:v for k,v in c.items() if k!="key"}, "encrypted":bool(c.get("key"))}

def numeric(v):
    return isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v)

def fahrenheit(c):
    return round(c*1.8+32,2) if numeric(c) else None

def finite(v):
    if isinstance(v,bool):
        return v
    if numeric(v):
        return round(v,5)
    if isinstance(v,str) and v:
        return v[:12000]
    return None

def enum_name(v):
    return getattr(v,"name",str(v)) if v is not None else None

def status_value(e,s):
    """Never transform missing states into zero. ESPHome temp units are explicit."""
    if s is None or getattr(s,"missing_state",False):
        return None
    kind=type(e).__name__
    if kind=="ClimateInfo":
        return {"temperature":fahrenheit(getattr(s,"current_temperature",None)),
                "heat":fahrenheit(getattr(s,"target_temperature_low",None)),
                "cool":fahrenheit(getattr(s,"target_temperature_high",None)),
                "mode":enum_name(getattr(s,"mode",None)),
                "action":enum_name(getattr(s,"action",None)),
                "preset":getattr(s,"custom_preset","") or enum_name(getattr(s,"preset",None))}
    if kind=="TimeInfo":
        h,m=getattr(s,"hour",None),getattr(s,"minute",None)
        return f"{h:02}:{m:02}" if type(h) is int and type(m) is int and 0<=h<24 and 0<=m<60 else None
    if kind=="CoverInfo":
        p=getattr(s,"position",None)
        return round(p*100,2) if numeric(p) and 0<=p<=1 else None
    v=finite(getattr(s,"state",None))
    if numeric(v) and getattr(e,"unit_of_measurement","") in ("°C","C"):
        v=fahrenheit(v)
    return v

# Explicit allowlist: no WiFi/network, dealer or account text is returned, even if
# future firmware exposes it. The safe diagnostic catalogue is intentionally broad.
SAFE_TEXT={
 "Clock Sync Result","Comfort Profiles","Fault History","Heat Source",
 "IDU Manufacture Date","ODU Manufacture Date","Thermostat Manufacture Date",
 "InfinitESP Version",
}
ZONE_RE=re.compile(r"^Zone ([1-8]) (Climate|Damper|Away|Hold Minutes|Hold Until|Hold State|Humidity|Occupancy|Temperature|Fan Mode|Name)$")
SAFE_SENSOR=set("""
Airflow CFM|Blower RPM|Bus Status|Compressor Running|Compressor RPM|Compressor Target RPM|Fault Timestamp|Filter Level|Humidifier Pad Level|IDU Humidifier|IDU Blower Cycles|IDU Blower Hours|IDU Heat Stage|IDU High Heat Cycles|IDU High Heat Hours|IDU Low Heat Cycles|IDU Low Heat Hours|IDU Power-On Cycles|IDU Power-On Hours|IDU Static Pressure|ODU Coil Temp|ODU Commanded Stage|ODU Cool Cycles|ODU Cool Hours|ODU Defrost Cycles|ODU Defrost Hours|ODU Discharge Pressure|ODU Discharge Temp|ODU Expansion Valve|ODU Float 1|ODU Float 2|ODU Float 3|ODU Float 4|ODU Float 5|ODU Float 6|ODU Heat Cycles|ODU Heat Hours|ODU Line Voltage|ODU Operating Mode|ODU Outdoor Temp|ODU Power-On Cycles|ODU Power-On Hours|ODU Requested CFM|ODU Stage|ODU Suction Pressure|ODU Suction Superheat|ODU Suction Temp|Outdoor Temperature|UV Lamp Level|Vacation Max Temp|Vacation Min Temp|Ventilator Filter Level|WiFi Signal
""".strip().split("|"))

def entity_label(e):
    name=e.name or ""
    # Match the documented entity names; custom-renamed entities are not inferred.
    if name in SAFE_TEXT or name in SAFE_SENSOR or ZONE_RE.fullmatch(name) or name in ("System Mode","Displayed Zone","Vacation Hours","Restart","Sync Thermostat Clock"):
        return name
    return None

def entity_info(e,s):
    name=entity_label(e)
    kind=type(e).__name__
    if not name:
        return None
    if kind=="TextSensorInfo" and name not in SAFE_TEXT and not (ZONE_RE.fullmatch(name) and name.endswith(("Hold State","Name"))):
        return None
    if kind not in ("SensorInfo","BinarySensorInfo","TextSensorInfo","ClimateInfo","CoverInfo","SwitchInfo","NumberInfo","TimeInfo","SelectInfo","ButtonInfo"):
        return None
    unit=getattr(e,"unit_of_measurement","")
    if unit in ("°C","C"):
        unit="°F"
    if kind=="CoverInfo":
        unit="%"
    result={"name":name,"kind":kind.replace("Info",""),"value":status_value(e,s),
            "unit":unit,"advanced":bool(getattr(e,"disabled_by_default",False))}
    if kind=="SelectInfo":
        result["options"]=list(e.options)
    if kind=="NumberInfo":
        result.update(min=float(e.min_value),max=float(e.max_value),step=float(e.step))
    if kind=="ClimateInfo":
        result.update(modes=[enum_name(x) for x in e.supported_modes],
                      presets=[enum_name(x).title() for x in e.supported_presets]+list(e.supported_custom_presets),
                      min=fahrenheit(e.visual_min_temperature),max=fahrenheit(e.visual_max_temperature))
    return result

def choice(value,mapping):
    if value is None:
        return 0
    v=str(value).lower().replace("_"," ").strip()
    return next((k for k,label in mapping.items() if label.lower()==v),0)

def boolean(v):
    return 2 if v is True else 1 if v is False else 0

def hold(v):
    if not isinstance(v,str):
        return 0
    s=v.lower()
    if "permanent" in s or "indefinite" in s:
        return 3
    if "until" in s or "timer" in s:
        return 2
    if "schedule" in s or s=="off":
        return 1
    return 0

# Common driver definitions per diagnostic group. Fields use exact ESPHome names.
# Units not reliably standardized in IoX are labelled explicitly with raw UOM 56.
GROUPS={
 "indoor":("Indoor Unit",[
  ("Airflow CFM","Airflow (CFM)","number"),("Blower RPM","Blower speed (RPM)","number"),
  ("IDU Static Pressure","Static pressure (inH2O)","number"),("IDU Heat Stage","Heat stage","number"),
  ("Heat Source","Heat source","heat_source"),("IDU Humidifier","Humidifier","yesno")]),
 "indoor_hours":("Indoor Runtime",[
  (f"IDU {n} {m}",f"{n} {m.lower()}","number") for n in ("Blower","High Heat","Low Heat","Power-On") for m in ("Cycles","Hours")]),
 "outdoor":("Outdoor Unit",[
  ("ODU Outdoor Temp","Outdoor temperature","temperature"),("ODU Coil Temp","Coil temperature","temperature"),
  ("ODU Line Voltage","Line voltage (V)","number"),("ODU Stage","Operating stage","number"),
  ("ODU Commanded Stage","Commanded stage","number"),("ODU Operating Mode","Operating mode (raw code)","number"),
  ("Compressor Running","Compressor running","yesno"),("Compressor RPM","Compressor speed (RPM)","number"),
  ("Compressor Target RPM","Target speed (RPM)","number"),("ODU Requested CFM","Requested airflow (CFM)","number")]),
 "refrigerant":("Refrigerant Diagnostics",[
  ("ODU Discharge Temp","Discharge temperature","temperature"),("ODU Suction Temp","Suction temperature","temperature"),
  ("ODU Discharge Pressure","Discharge pressure (PSI)","number"),("ODU Suction Pressure","Suction pressure (PSI)","number"),
  ("ODU Suction Superheat","Suction superheat (F difference)","number"),("ODU Expansion Valve","Expansion valve","percent"),
  *[(f"ODU Float {i}",f"Raw float {i}","number") for i in range(1,7)]]),
 "outdoor_hours":("Outdoor Runtime",[
  (f"ODU {n} {m}",f"{n} {m.lower()}","number") for n in ("Cool","Heat","Defrost","Power-On") for m in ("Cycles","Hours")]),
 "maintenance":("Maintenance",[
  ("Filter Level","Filter level","percent"),("Humidifier Pad Level","Humidifier pad level","percent"),
  ("UV Lamp Level","UV lamp level","percent"),("Ventilator Filter Level","Ventilator filter level","percent")]),
 "diagnostics":("Bus Diagnostics",[
  ("$rx","RX frames","number"),("$tx","TX frames","number"),("$crc","CRC failures","number"),
  ("$exp","Expected replies","number"),("$got","Received replies","number"),("$to","Reply timeouts","number"),
  ("$ovf","Buffer overflows","number"),("$rsync","Resynchronizations","number"),("$up","Bridge uptime (s)","number"),
  ("$ing","Ingress drops","number"),("$ack","Acknowledgments","number"),("$hwm","Buffer high-water mark","number"),("$prg","Progress counter (raw)","number"),("$pp","PP counter (raw)","number"),
  ("Fault Timestamp","Last fault timestamp (Unix s)","number")]),
}

ADVANCED_GROUPS={"indoor_hours","outdoor_hours","refrigerant"}
ENUMS={"connection":CONNECTION,"quality":QUALITY,"mode":MODES,"fan":FANS,"action":ACTIONS,
       "hold":HOLDS,"heat_source":HEAT_SOURCES,"yesno":YESNO,"preset":PRESETS,"command_result":COMMAND_RESULT}

def encode(value,kind):
    if kind=="yesno": return boolean(value)
    if kind=="heat_source": return choice(value,HEAT_SOURCES)
    if kind=="hold": return hold(value)
    if kind in ENUMS: return choice(value,ENUMS[kind])
    if not numeric(value): return UNKNOWN
    return round(value,2)

def group_values(fields,read,online):
    vals={}
    n=0
    for idx,(key,label,kind) in enumerate(fields,1):
        v=read(key) if online else None
        coded=encode(v,kind)
        vals[f"GV{idx}"]=coded
        if coded not in (UNKNOWN,) and (kind not in ENUMS or coded!=0):
            n+=1
    vals["ST"]=0 if n==0 else 1 if n==len(fields) else 2
    return vals
