"""Obciążenie i temperatura karty graficznej, z tych samych źródeł co Menedżer zadań."""
import ctypes
import re
from ctypes import wintypes

GET_SEGMENT_SIZE, ADAPTER_TYPE, ADAPTER_PERFORMANCE = 3, 15, 62
RENDERS = 1
COUNTER = r"\GPU Engine(*)\Utilization Percentage"
FORMAT_DOUBLE, MORE_DATA = 0x200, ctypes.c_int32(0x800007D2).value

gdi32 = ctypes.WinDLL("gdi32")
pdh = ctypes.WinDLL("pdh")


class Luid(ctypes.Structure):
    _fields_ = [("low", wintypes.DWORD), ("high", wintypes.LONG)]


class Adapter(ctypes.Structure):
    _fields_ = [("handle", wintypes.UINT), ("luid", Luid), ("sources", wintypes.ULONG),
                ("precise", wintypes.BOOL)]


class Adapters(ctypes.Structure):
    _fields_ = [("count", wintypes.ULONG), ("items", ctypes.POINTER(Adapter))]


class Query(ctypes.Structure):
    _fields_ = [("adapter", wintypes.UINT), ("type", ctypes.c_int), ("data", ctypes.c_void_p),
                ("size", wintypes.UINT)]


class SegmentSize(ctypes.Structure):
    _fields_ = [("dedicated", ctypes.c_uint64), ("system", ctypes.c_uint64), ("shared", ctypes.c_uint64)]


class Performance(ctypes.Structure):
    _fields_ = [("index", ctypes.c_uint32), ("memory_frequency", ctypes.c_uint64),
                ("max_frequency", ctypes.c_uint64), ("max_overclock", ctypes.c_uint64),
                ("memory_bandwidth", ctypes.c_uint64), ("bus_bandwidth", ctypes.c_uint64),
                ("fan", wintypes.ULONG), ("power", wintypes.ULONG),  # 0.1 % of the limit, not watts
                ("temperature", wintypes.ULONG), ("state", ctypes.c_ubyte)]


class CounterValue(ctypes.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("status", wintypes.DWORD), ("value", ctypes.c_double)]


pdh.PdhOpenQueryW.argtypes = (wintypes.LPCWSTR, ctypes.c_size_t, ctypes.POINTER(wintypes.HANDLE))
pdh.PdhAddEnglishCounterW.argtypes = (wintypes.HANDLE, wintypes.LPCWSTR, ctypes.c_size_t,
                                      ctypes.POINTER(wintypes.HANDLE))
pdh.PdhCollectQueryData.argtypes = pdh.PdhCloseQuery.argtypes = (wintypes.HANDLE,)
pdh.PdhGetFormattedCounterArrayW.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                             ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p)


def query(adapter, kind, result):
    request = Query(adapter.handle, kind, ctypes.addressof(result), ctypes.sizeof(result))
    return gdi32.D3DKMTQueryAdapterInfo(ctypes.byref(request)) == 0


def renders(adapter):
    """False for a virtual display. It repeats the memory of the real card, but has no usage counters."""
    flags = wintypes.UINT(RENDERS)
    query(adapter, ADAPTER_TYPE, flags)
    return bool(flags.value & RENDERS)


def main_card():
    """The adapter with the most memory of its own, or None. Close its handle after use."""
    adapters = Adapters()
    if gdi32.D3DKMTEnumAdapters2(ctypes.byref(adapters)) or not adapters.count:
        return None
    items = (Adapter * adapters.count)()
    adapters.items = items
    if gdi32.D3DKMTEnumAdapters2(ctypes.byref(adapters)):
        return None
    best, size = None, 0
    for adapter in items[:adapters.count]:
        memory = SegmentSize()
        if renders(adapter) and query(adapter, GET_SEGMENT_SIZE, memory) and memory.dedicated > size:
            best, size = adapter, memory.dedicated
    for adapter in items[:adapters.count]:
        if best is None or adapter.handle != best.handle:
            close(adapter)
    return best


def close(adapter):
    handle = wintypes.UINT(adapter.handle)
    gdi32.D3DKMTCloseAdapter(ctypes.byref(handle))


def busiest_engine(values, luid):
    """Add up processes on each engine of the card and return the busiest, like Task Manager."""
    engines = {}
    for name, value in values:
        match = re.search(r"luid_(0x\w+)_(0x\w+)_(phys_\d+_eng_\d+)", name)
        if match and (int(match[1], 16), int(match[2], 16)) == luid:
            engines[match[3]] = engines.get(match[3], 0) + value
    return min(100, round(max(engines.values()))) if engines else None


class Card:
    def __init__(self):
        self.adapter = main_card()
        self.query = wintypes.HANDLE()
        self.counter = wintypes.HANDLE()
        if pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.query)):
            self.query = None
        elif pdh.PdhAddEnglishCounterW(self.query, COUNTER, 0, ctypes.byref(self.counter)):
            pdh.PdhCloseQuery(self.query)
            self.query = None
        else:
            pdh.PdhCollectQueryData(self.query)  # usage is a difference of two readings

    def temperature(self):
        data = Performance()
        if self.adapter and query(self.adapter, ADAPTER_PERFORMANCE, data) and data.temperature:
            return round(data.temperature / 10)
        return None

    def load(self):
        if not self.query or not self.adapter or pdh.PdhCollectQueryData(self.query):
            return None
        size, count = wintypes.DWORD(), wintypes.DWORD()
        buffer = None
        for _ in range(3):  # the list can grow between the two calls
            result = pdh.PdhGetFormattedCounterArrayW(self.counter, FORMAT_DOUBLE, ctypes.byref(size),
                                                      ctypes.byref(count), buffer)
            if result != MORE_DATA:
                break
            buffer = ctypes.create_string_buffer(size.value)
        if result or buffer is None:
            return None
        items = ctypes.cast(buffer, ctypes.POINTER(CounterValue))[:count.value]
        luid = self.adapter.luid
        return busiest_engine(((item.name, item.value) for item in items if item.status <= 1),
                              (luid.high & 0xFFFFFFFF, luid.low))
