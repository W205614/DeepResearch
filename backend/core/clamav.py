"""ClamAV INSTREAM adapter. The caller owns quarantine persistence."""
import asyncio
import re
import struct

from .errors import ServiceError


class ScanUnavailable(ServiceError):
    """The scanner cannot make a safety decision; callers must fail closed."""


class ScanRejected(ServiceError):
    """The scanner rejected content; callers retain it only in quarantine."""


async def _request(settings, content: bytes | None) -> bytes:
    reader, writer = await asyncio.open_connection(settings.clamav_host, settings.clamav_port)
    try:
        if content is None:
            writer.write(b"zVERSION\0")
        else:
            writer.write(b"zINSTREAM\0")
            for index in range(0, len(content), 65536):
                part = content[index:index + 65536]
                writer.write(struct.pack("!I", len(part)) + part)
            writer.write(struct.pack("!I", 0))
        await writer.drain()
        return await reader.readuntil(b"\0")
    finally:
        writer.close()
        await writer.wait_closed()


async def check_database(settings) -> None:
    # A daemon with only bytecode.cvd responds to PING without an active daily database.
    result = await _request(settings, None)
    if not re.fullmatch(rb"ClamAV [^/\0]+/[1-9][0-9]*/[^\0]+\0", result):
        raise ScanUnavailable("文件扫描病毒库未就绪，资料保持隔离")


async def scan(settings, content: bytes) -> None:
    if settings.document_scan_mode != "clamav":
        return
    try:
        async with asyncio.timeout(5):
            await check_database(settings)
        async with asyncio.timeout(20):
            result = await _request(settings, content)
    except (OSError, EOFError, asyncio.LimitOverrunError) as exc:
        raise ScanUnavailable("文件扫描服务不可用，资料保持隔离，尚未进入资料库") from exc
    if result.endswith(b" FOUND\0"):
        raise ScanRejected("文件安全扫描未通过，资料已隔离，不能用于研究或导出")
    if result != b"stream: OK\0":
        raise ScanUnavailable("文件扫描结果无效，资料保持隔离")
