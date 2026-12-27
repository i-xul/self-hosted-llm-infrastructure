"""Windows DXGI GPU identification and memory counter mapping."""

import ctypes
import re
import sys
import uuid

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class GPUAdapter:
    name: str
    vendor_id: int
    dedicated_bytes: int
    luid_high: int
    luid_low: int
    aliases: tuple[tuple[int, int], ...] = ()


class LUID(ctypes.Structure):
    _fields_ = [
        ("LowPart", ctypes.c_uint32),
        ("HighPart", ctypes.c_int32),
    ]


class AdapterDescription(ctypes.Structure):
    _fields_ = [
        ("Description", ctypes.c_wchar * 128),
        ("VendorId", ctypes.c_uint32),
        ("DeviceId", ctypes.c_uint32),
        ("SubSysId", ctypes.c_uint32),
        ("Revision", ctypes.c_uint32),
        ("DedicatedVideoMemory", ctypes.c_size_t),
        ("DedicatedSystemMemory", ctypes.c_size_t),
        ("SharedSystemMemory", ctypes.c_size_t),
        ("AdapterLuid", LUID),
    ]


def com_method(pointer, index, return_type, *argument_types):
    table = ctypes.cast(
        pointer,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
    ).contents

    function_type = ctypes.WINFUNCTYPE(
        return_type,
        ctypes.c_void_p,
        *argument_types,
    )

    return function_type(table[index])


def release(pointer):
    com_method(pointer, 2, ctypes.c_uint32)(pointer)


def enumerate_adapters():
    """Enumerate display adapters through DXGI."""

    if sys.platform != "win32":
        raise RuntimeError("DXGI monitoring requires Windows.")

    dxgi = ctypes.WinDLL("dxgi.dll")

    factory_id = ctypes.create_string_buffer(
        uuid.UUID(
            "770aae78-f26f-4dba-a829-253c83d1b387"
        ).bytes_le
    )

    factory = ctypes.c_void_p()

    create = dxgi.CreateDXGIFactory1

    create.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]

    create.restype = ctypes.c_int32

    result = create(
        ctypes.byref(factory_id),
        ctypes.byref(factory),
    )

    if result != 0 or not factory.value:
        raise RuntimeError(
            f"CreateDXGIFactory1 failed: {result & 0xffffffff:#x}"
        )

    adapters = []

    try:
        enum = com_method(
            factory,
            12,
            ctypes.c_int32,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_void_p),
        )

        for index in range(64):
            adapter = ctypes.c_void_p()

            result = enum(
                factory,
                index,
                ctypes.byref(adapter),
            )

            if (result & 0xffffffff) == 0x887A0002:
                break

            if result != 0 or not adapter.value:
                raise RuntimeError(
                    f"DXGI adapter enumeration failed: {result}"
                )

            try:
                description = AdapterDescription()

                get_description = com_method(
                    adapter,
                    8,
                    ctypes.c_int32,
                    ctypes.POINTER(AdapterDescription),
                )

                result = get_description(
                    adapter,
                    ctypes.byref(description),
                )

                if result != 0:
                    raise RuntimeError(
                        f"DXGI adapter description failed: {result}"
                    )

                adapters.append(
                    GPUAdapter(
                        name=description.Description,
                        vendor_id=description.VendorId,
                        dedicated_bytes=description.DedicatedVideoMemory,
                        luid_high=(
                            description.AdapterLuid.HighPart
                            & 0xffffffff
                        ),
                        luid_low=description.AdapterLuid.LowPart,
                    )
                )

            finally:
                release(adapter)
        else:
            raise RuntimeError("DXGI adapter enumeration limit reached.")

    finally:
        release(factory)

    return adapters


def choose_target_adapter(
    adapters,
    *,
    verified_controller_count=None,
):
    """Select one physical GPU with optionally multiple DXGI identities."""

    matches = [
        adapter
        for adapter in adapters
        if adapter.vendor_id == 0x1002
        and "RX 7800 XT" in adapter.name.upper()
        and adapter.dedicated_bytes > 0
    ]

    if verified_controller_count is not None:
        if verified_controller_count != 1:
            raise RuntimeError(
                "Expected one physical RX 7800 XT controller."
            )

    if len(matches) == 1:
        return matches[0]

    if len(matches) < 2 or verified_controller_count != 1:
        raise RuntimeError(
            "Expected exactly one AMD Radeon RX 7800 XT."
        )

    capacities = {
        adapter.dedicated_bytes
        for adapter in matches
    }

    identities = {
        (adapter.luid_high, adapter.luid_low)
        for adapter in matches
    }

    if len(capacities) != 1:
        raise RuntimeError(
            "DXGI aliases report inconsistent GPU capacities."
        )

    if len(identities) != len(matches):
        raise RuntimeError(
            "Duplicate DXGI adapter identities."
        )

    matches.sort(
        key=lambda item: (item.luid_high, item.luid_low)
    )

    primary = matches[0]

    aliases = tuple(
        (adapter.luid_high, adapter.luid_low)
        for adapter in matches[1:]
    )

    return replace(primary, aliases=aliases)


def counter_measurement_for_adapter(
    adapter, counters, *, allow_partial=False
):
    """Conservatively combine counters for verified GPU identities."""

    pattern = re.compile(
        r"luid_0x([0-9a-f]+)_0x([0-9a-f]+)_phys_([0-9]+)",
        re.IGNORECASE,
    )

    identities = {
        (adapter.luid_high, adapter.luid_low),
        *adapter.aliases,
    }

    matched = {}
    seen = set()

    for counter in counters:
        match = pattern.fullmatch(counter["name"])

        if not match:
            continue

        identity = (
            int(match.group(1), 16),
            int(match.group(2), 16),
        )

        if identity not in identities:
            continue

        key = (*identity, int(match.group(3)))
        usage = counter["dedicated_bytes"]

        if (
            key in matched
            or type(usage) is not int
            or usage < 0
        ):
            raise RuntimeError(
                "Invalid or duplicate GPU memory counter."
            )

        matched[key] = usage
        seen.add(identity)

    if not seen or (seen != identities and not allow_partial):
        raise RuntimeError(
            f"No matching GPU memory counters for all "
            f"{adapter.name} identities. "
            f"Missing: {sorted(identities - seen)}"
        )

    return {
        "dedicated_bytes": sum(matched.values()),
        "observed_identities": tuple(sorted(seen)),
        "missing_identities": tuple(sorted(identities - seen)),
        "complete": seen == identities,
    }


def dedicated_usage_for_adapter(adapter, counters):
    """Strict compatibility interface for GPU memory counters."""
    return counter_measurement_for_adapter(
        adapter, counters
    )["dedicated_bytes"]
