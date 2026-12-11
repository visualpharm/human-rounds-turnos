"""referral_files.py — what a referral or lab file is, by its bytes and never by what the client says.

The extension a stored (or temporary) file gets and the Content-Type it is served with come from the magic
bytes; the declared mime and filename only matter inside the allowlist. A file with <script> declared as an
image would otherwise be saved with an .html extension and served as executable from our own origin (stored
XSS, review 2026-11-04). Used by the referral store (`modules/turnos/booking_referrals.py`) and by the lab
upload (`ai/lab_upload.py`), which is why it is core and not a module."""

_EXT_BY_MIME = {
    "image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg",
    "image/webp": "webp", "image/heic": "heic", "image/gif": "gif",
    "application/pdf": "pdf",
}

_REFERRAL_EXTS = {"png", "jpg", "jpeg", "webp", "heic", "gif", "pdf"}


def sniff(data):
    """REAL extension via magic bytes, or None. The client's mime/filename
    isn't trusted: a file with <script> declared as an image would be saved
    with an .html extension and the static fallback would serve it as
    executable from our own origin (stored XSS)."""
    if not data:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:4] == b"%PDF":
        return "pdf"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1", b"ftypmsf1", b"ftyphevc"):
        return "heic"
    return None


_SERVED_MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp",
                "pdf": "application/pdf", "gif": "image/gif", "heic": "image/heic"}


def served_type(data):
    """Content-Type a stored referral is SERVED with: what its bytes say, never
    the mime the patient declared. A declared text/html or image/svg+xml
    would run script on the panel origin (stored XSS, review 2026-11-04);
    bytes that match no allowlisted format go out as an attachment."""
    return _SERVED_MIME.get(sniff(data) or "", "application/octet-stream")


def ext_for(orden_bytes, orden_mime, orden_filename):
    # 1) magic bytes rule.
    ext = sniff(orden_bytes)
    if ext:
        return ext
    # 2) no bytes (moving a pending one) or unrecognized: fall back to the
    #    declared mime/extension, but ALWAYS within the allowlist — never
    #    html/svg/js/xml.
    ext = _EXT_BY_MIME.get((orden_mime or "").lower())
    if not ext and orden_filename and "." in orden_filename:
        ext = orden_filename.rsplit(".", 1)[1].lower()[:5]
    return ext if ext in _REFERRAL_EXTS else "bin"
