"""Shared node/profile schema; stable driver names and editor types."""
from core import GROUPS, ENUMS, UNKNOWN

SYSTEM_FIELDS=[
 ("Bus online","yesno"),("System mode","mode"),("Outdoor temperature","temperature"),
 ("WiFi signal (dBm)","number"),("Vacation duration (hours)","number"),
 ("Displayed zone","number"),("Active zones","count"),("Last command","command_result"),
 ("Vacation min temperature","temperature"),("Vacation max temperature","temperature")]
ZONE_FIELDS=[
 ("Room temperature","temperature"),("Humidity","percent"),("Heat setpoint","temperature"),
 ("Cool setpoint","temperature"),("Mode","mode"),("Operating action","action"),
 ("Fan mode","fan"),("Hold status","hold"),("Hold minutes","number"),
 ("Thermostat occupancy","yesno"),("Away","yesno"),("Damper (reported)","percent"),("Comfort preset","preset"),("Hold end (minutes after midnight)","number")]
NODE_IDS={"controller":"carrierctrl","system":"carriersys","zone":"carrierzone",
          "indoor":"carrieridu","indoor_hours":"carrieridurt","outdoor":"carrierodu",
          "refrigerant":"carrierref","outdoor_hours":"carrierodurt",
          "maintenance":"carriermaint","diagnostics":"carrierdiag"}
DRIVERS={
 "controller":[("ST","Connection","connection"),("GV1","Configured systems","count"),("GV2","Systems online","count")],
 "system":[("ST","Connection","connection")]+[(f"GV{i}",n,k) for i,(n,k) in enumerate(SYSTEM_FIELDS,1)],
 "zone":[("ST","Data availability","quality")]+[(f"GV{i}",n,k) for i,(n,k) in enumerate(ZONE_FIELDS,1)],
}
for gid,(_,fields) in GROUPS.items():
    DRIVERS[gid]=[("ST","Data availability","quality")]+[(f"GV{i}",n,k) for i,(_,n,k) in enumerate(fields,1)]
COMMANDS={
 "controller":{"QUERY":("Query",None),"REFRESH":("Refresh",None)},
 "system":{"QUERY":("Query",None),"SET_MODE":("Set system mode","mode_command"),
           "SET_VACATION":("Vacation hours","vacation_command"),"SET_DISPLAY":("Displayed zone","zone_command")},
 "zone":{"QUERY":("Query",None),"SET_HEAT":("Set heat","setpoint"),"SET_COOL":("Set cool","setpoint"),
         "SET_MODE":("Set system mode","mode_command"),"SET_FAN":("Set fan","fan_command"),
         "SET_HOLD":("Timed hold (minutes)","hold_command"),"PERMANENT":("Permanent hold",None),
         "SCHEDULE":("Resume schedule",None),"AWAY_ON":("Away",None),"AWAY_OFF":("Cancel Away",None),
         "SET_PRESET":("Comfort preset","preset_command"),"SET_UNTIL":("Hold until (minutes after midnight)","clock_command")},
}
for gid in GROUPS: COMMANDS[gid]={"QUERY":("Query",None)}
RANGES={
 "number":(56,-9999,2147483647,2,None),
 "count":(56,0,1000,0,None),
 "temperature":(17,-9999,1000,2,None),
 "percent":(51,-9999,100,2,None),
 "setpoint":(17,40,99,0,1),
 "vacation_command":(56,0,8760,0,1),
 "zone_command":(56,1,8,0,1),
 "hold_command":(56,0,1425,0,15),
 "clock_command":(56,0,1439,0,1),
}
COMMAND_ENUMS={"mode_command":{k:v for k,v in ENUMS["mode"].items() if k},
               "fan_command":{k:v for k,v in ENUMS["fan"].items() if k},
               "preset_command":{k:v for k,v in ENUMS["preset"].items() if k}}
def driver_uom(editor):
    return RANGES[editor][0] if editor in RANGES else 25
def default(editor):
    return UNKNOWN if editor in ("number","temperature","percent") else 0
