"""Bounded read-only REPORT and documented SAM ASCII verbs; never raw writes."""
import json
import socket
import time
from core import UserError

REPORT_KEYS=("up","rx","tx","crc","ing","rsync","exp","got","to","ack","hwm","ovf","prg","pp")

def exchange(host,port,command,report=False,timeout=8):
    if "\r" in command or "\n" in command:
        raise UserError("Invalid command.")
    deadline=time.monotonic()+timeout
    buf=b""
    received=0
    with socket.create_connection((host,port),timeout=timeout) as s:
        s.sendall((command+"\r\n").encode("ascii"))
        while time.monotonic()<deadline:
            s.settimeout(max(.1,deadline-time.monotonic()))
            data=s.recv(16384)
            if not data:
                break
            received+=len(data)
            if received>1048576:
                raise UserError("Bridge response exceeded size limit.")
            buf+=data
            while b"\n" in buf:
                line,buf=buf.split(b"\n",1)
                line=line.strip()
                if report:
                    if line.startswith(b"{"):
                        value=json.loads(line)
                        return {k:value[k] for k in REPORT_KEYS
                                if type(value.get(k)) in (int,float) and 0<=value[k]<1e15}
                else:
                    text=line.decode("utf-8",errors="replace")
                    prefix=command.split("!",1)[0].split("?",1)[0]
                    if text.startswith(prefix+":") or text=="ACK" or text.startswith("NAK"):
                        return text
    raise UserError("No matching reply from the ESP32.")

def report(host,port):
    return exchange(host,port,"REPORT?",report=True)

def sam_write(host,port,cmd):
    answer=exchange(host,port,cmd)
    # Local ACK acknowledges acceptance only; wait for independent state updates.
    if answer.split(":")[-1].strip().split()[:1]!=["ACK"]:
        raise UserError("The bridge refused the requested command.")
    return True
