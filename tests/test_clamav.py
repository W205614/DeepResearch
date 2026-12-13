"""Wire-level upload safety checks against an isolated ClamD peer."""
import asyncio
from types import SimpleNamespace

import pytest

from backend.core.clamav import ScanRejected, ScanUnavailable, scan


@pytest.mark.parametrize(("version", "reply", "error"), [
    (b"ClamAV 1.4.7", None, ScanUnavailable),
    (b"COMMAND UNAVAILABLE", None, ScanUnavailable),
    (b"ClamAV 1.4.7/28208/Fri Dec 11", b"stream: OK", None),
    (b"ClamAV 1.4.7/28208/Fri Dec 11", b"stream: NOT OK", ScanUnavailable),
    (b"ClamAV 1.4.7/28208/Fri Dec 11", b"stream: Test FOUND", ScanRejected),
])
async def test_upload_requires_database_before_sending_content(version, reply, error):
    received = []

    async def peer(reader, writer):
        try:
            command = await reader.readuntil(b"\0")
            received.append(command)
            if command == b"zVERSION\0":
                writer.write(version + b"\0")
            elif reply is not None:
                received.append(await reader.readexactly(11))
                writer.write(reply + b"\0")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    async with await asyncio.start_server(peer, "127.0.0.1", 0) as server:
        settings = SimpleNamespace(document_scan_mode="clamav", clamav_host="127.0.0.1",
                                   clamav_port=server.sockets[0].getsockname()[1])
        if error:
            with pytest.raises(error):
                await scan(settings, b"abc")
        else:
            await scan(settings, b"abc")
    assert received == ([b"zVERSION\0"] if reply is None else [
        b"zVERSION\0", b"zINSTREAM\0", b"\0\0\0\x03abc\0\0\0\0",
    ])
