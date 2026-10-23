"""Fail-closed project paths/configuration; not an OS sandbox."""
import os
import re
import socket
import stat
import ipaddress
from pathlib import Path

class ConfigError(ValueError):
    pass

def canonical_listener(host,port,expected_port):
    address=ipaddress.ip_address(host)
    canonical=str(getattr(address,"ipv4_mapped",None) or address)
    if canonical!="127.0.0.1" or port!=expected_port:raise ConfigError("UNEXPECTED_LISTEN_ADDRESS")
    return canonical

def safe_path(path, allowed):
    raw = os.fspath(path)
    p, root = Path(raw).absolute(), Path(allowed).absolute()
    if raw.startswith(("//", "\\\\")) or ".." in Path(raw).parts:
        raise ConfigError("PATH_UNSAFE")
    if not p.is_relative_to(root):
        raise ConfigError("PATH_OUTSIDE_PROJECT")
    for part in [p, *p.parents]:
        if part.exists() or part.is_symlink():
            info = part.lstat()
            if part.is_symlink() or getattr(info, "st_file_attributes", 0) & 0x400:
                raise ConfigError("REPARSE_POINT")
    if p.resolve().is_relative_to(root.resolve()) is False:
        raise ConfigError("PATH_ESCAPES")
    return p

def port_available(port):
    try:
        with socket.socket() as s:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False

def validate_config(doc, project):
    fields={"schema_version","synthetic_only","run_id","runtime_root","instance_prefix","host","ports","capabilities"}
    if not isinstance(doc,dict) or set(doc)!=fields:
        raise ConfigError("EXPLICIT_CONFIG_REQUIRED")
    if doc["schema_version"]!="rwe-lab/0.2" or doc["synthetic_only"] is not True:
        raise ConfigError("SYNTHETIC_ONLY")
    if not isinstance(doc["run_id"],str) or not re.fullmatch(r"SYN-[A-Za-z0-9-]{1,60}",doc["run_id"]) or doc["instance_prefix"]!="SYN":
        raise ConfigError("SYNTHETIC_INSTANCE_REQUIRED")
    if doc["host"]!="127.0.0.1":
        raise ConfigError("LOOPBACK_ONLY")
    expected={"app","identity","policy","odd","even"}
    ports=doc["ports"]
    if not isinstance(ports,dict) or set(ports)!=expected or any(type(p)!=int or not 1024<=p<=65535 for p in ports.values()) or len(set(ports.values()))!=5:
        raise ConfigError("EXPLICIT_DISTINCT_PORTS_REQUIRED")
    if not isinstance(doc["capabilities"],list) or any(not isinstance(x,str) for x in doc["capabilities"]) or len(doc["capabilities"])!=3 or set(doc["capabilities"])!={"csv","provenance","research"}:
        raise ConfigError("CAPABILITY_NOT_ALLOWED")
    if not isinstance(doc["runtime_root"],str):raise ConfigError("EXPLICIT_RUNTIME_ROOT_REQUIRED")
    target=safe_path(doc["runtime_root"],Path(project)/".runtime")
    if target != Path(project).absolute()/".runtime"/doc["run_id"]:
        raise ConfigError("RUN_ROOT_MISMATCH")
    return doc

