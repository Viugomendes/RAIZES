"""Sends a file whole or in parts ("Range" requests).

The iPhone only plays a video when the server sends the parts it asks for, and
every browser needs them to jump to another minute.
"""
import re

from django.http import HttpResponse, StreamingHttpResponse

BLOCK = 64 * 1024
_RANGE = re.compile(r"bytes=([0-9]{0,18})-([0-9]{0,18})")


def _part(path, start, length):
    """The bytes asked for, read from the disk little by little."""
    with open(path, "rb") as file:
        file.seek(start)
        while length > 0 and (block := file.read(min(BLOCK, length))):
            length -= len(block)
            yield block


def _wanted(request, size):
    """(start, end) of the part asked for, or None for the whole file.

    The start may be after the end of the file. What is not understood, or asks
    for several parts, gets the whole file, as the standard (RFC 9110) allows.
    """
    match = _RANGE.fullmatch(request.headers.get("Range", ""))
    # If-Range: "only if the file is still the same", and we give no version to compare.
    if request.method != "GET" or "If-Range" in request.headers or not match or not any(match.groups()):
        return None
    first, last = match.groups()
    if not first:  # the last bytes of the file
        return max(size - int(last), 0) if int(last) else size, size - 1
    if last and int(last) < int(first):
        return None
    return int(first), min(int(last), size - 1) if last else size - 1


def file_response(request, path, content_type):
    size = path.stat().st_size
    part = _wanted(request, size)
    start, end = part or (0, size - 1)
    if start >= size:
        return HttpResponse(status=416, headers={"Content-Range": f"bytes */{size}"})
    length = end - start + 1
    if request.method == "HEAD":
        response = HttpResponse()
    else:
        response = StreamingHttpResponse(_part(path, start, length))
    if part:
        response.status_code = 206
        response["Content-Range"] = f"bytes {start}-{end}/{size}"
    response["Content-Type"] = content_type
    response["Content-Length"] = length
    response["Accept-Ranges"] = "bytes"
    return response
