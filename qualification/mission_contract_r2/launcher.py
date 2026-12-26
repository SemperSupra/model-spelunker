"""Synthetic Linux write-containment launcher. No read/network isolation claim."""
import ctypes as C
import os
import platform
import sys

def restrict_writes(root):
    if sys.platform != "linux" or platform.machine() not in ("x86_64","aarch64"):
        raise RuntimeError("Linux x86_64/aarch64 required")
    libc=C.CDLL(None,use_errno=True)
    libc.syscall.restype=C.c_long
    def call(number,*args):
        result=libc.syscall(C.c_long(number),*args)
        if result<0:
            err=C.get_errno()
            raise OSError(err,os.strerror(err))
        return result
    abi=call(444,C.c_void_p(),C.c_size_t(0),C.c_uint(1))
    if abi<3:
        raise RuntimeError("Landlock ABI >= 3 required for truncate restriction")
    # Write/remove/create/refer/truncate. Deliberately do not handle reads or network.
    handled=sum(1<<n for n in (1,4,5,6,7,8,9,10,11,12,13,14))
    class Ruleset(C.Structure):
        _fields_=[("handled_access_fs",C.c_uint64)]
    class Beneath(C.Structure):
        _pack_=1
        _fields_=[("allowed_access",C.c_uint64),("parent_fd",C.c_int32)]
    rule=Ruleset(handled)
    fd=call(444,C.byref(rule),C.c_size_t(C.sizeof(rule)),C.c_uint(0))
    parent=os.open(root,os.O_PATH|os.O_CLOEXEC)
    try:
        path_rule=Beneath(handled,parent)
        call(445,C.c_int(fd),C.c_int(1),C.byref(path_rule),C.c_uint(0))
        if libc.prctl(38,1,0,0,0)!=0:
            err=C.get_errno()
            raise OSError(err,os.strerror(err))
        call(446,C.c_int(fd),C.c_uint(0))
    finally:
        os.close(parent)
        os.close(fd)

if __name__=="__main__":
    root,worker,*args=sys.argv[1:]
    restrict_writes(root)
    os.execv(sys.executable,[sys.executable,"-I","-B",worker,*args])
