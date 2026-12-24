"""Stop reading a request once it is larger than any allowed upload.

The framework reads a whole form before the endpoint, or even the sign-in
check, runs. So the size has to be checked while the body arrives.
"""

from starlette.exceptions import HTTPException

# Room for the multipart boundaries and headers around the file
FORM_OVERHEAD = 64 * 1024


class BodyLimit:
    def __init__(self, app, max_file_bytes: int):
        self.app = app
        self.max_bytes = max_file_bytes + FORM_OVERHEAD

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        received = 0

        async def limited_receive():
            nonlocal received
            if declared.isdigit() and int(declared) > self.max_bytes:
                raise HTTPException(413)
            message = await receive()
            received += len(message.get("body", b""))
            if received > self.max_bytes:
                raise HTTPException(413)
            return message

        await self.app(scope, limited_receive, send)
