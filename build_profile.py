"""Regenerate checked-in IoX profile from the shared schema."""
from pathlib import Path
from xml.etree import ElementTree as ET
from core import GROUPS, ENUMS
from profile_schema import *
ROOT=Path(__file__).parent/"profile"
def write(name,root):
    p=ROOT/name
    p.parent.mkdir(parents=True,exist_ok=True)
    ET.indent(root,space="  ")
    p.write_bytes(ET.tostring(root,encoding="utf-8",xml_declaration=True)+b"\n")
def main():
    editors=ET.Element("editors")
    for key,(uom,lo,hi,prec,step) in RANGES.items():
        e=ET.SubElement(editors,"editor",id=key)
        attrs=dict(uom=str(uom),min=str(lo),max=str(hi),prec=str(prec))
        if step: attrs["step"]=str(step)
        ET.SubElement(e,"range",attrs)
    nls=[]
    for key,labels in {**ENUMS,**COMMAND_ENUMS}.items():
        e=ET.SubElement(editors,"editor",id=key)
        ET.SubElement(e,"range",uom="25",subset=",".join(map(str,labels)),nls=key)
        nls.extend(f"{key}-{k} = {v}" for k,v in labels.items())
    for key,(uom,labels) in NATIVE_ENUMS.items():
        e=ET.SubElement(editors,"editor",id=key)
        ET.SubElement(e,"range",uom=str(uom),subset=",".join(map(str,labels)),nls=key)
        nls.extend(f"{key}-{k} = {v}" for k,v in labels.items())
    write("editor/editors.xml",editors)
    names={"controller":"Carrier Infinity Control","system":"HVAC System","zone":"Thermostat",
           **{key:name for key,(name,_) in GROUPS.items()}}
    defs=ET.Element("nodeDefs")
    for gid,nid in NODE_IDS.items():
        d=ET.SubElement(defs,"nodeDef",id=nid,nls=nid)
        nls.extend([f"ND-{nid}-NAME = {names[gid]}",f"ND-{nid}-ICON = "+("Thermostat" if gid=="zone" else "GenericCtl")])
        sts=ET.SubElement(d,"sts")
        for key,label,editor in DRIVERS[gid]:
            ET.SubElement(sts,"st",id=key,editor=editor)
            nls.append(f"ST-{nid}-{key}-NAME = {label}")
        cmds=ET.SubElement(d,"cmds");ET.SubElement(cmds,"sends");accept=ET.SubElement(cmds,"accepts")
        for cmd,(label,editor) in COMMANDS[gid].items():
            tag=ET.SubElement(accept,"cmd",id=cmd)
            if editor:
                attrs={"id":"","editor":editor}
                if gid=="zone" and cmd in ("CLISPH","CLISPC","CLIMD","CLIFS"):
                    attrs["init"]=cmd
                ET.SubElement(tag,"p",attrs)
            nls.append(f"CMD-{nid}-{cmd}-NAME = {label}")
    write("nodedef/nodedefs.xml",defs)
    # Standard command name translations are global on IoX; also keep node-specific labels.
    common={}
    for cmds in COMMANDS.values():
        for cmd,(name,editor) in cmds.items(): common[cmd]=name
    nls.extend(f"CMD-{cmd}-NAME = {name}" for cmd,name in common.items())
    (ROOT/"nls/en_us.txt").write_text("\n".join(nls)+"\n",encoding="utf-8")
if __name__=="__main__":main()
