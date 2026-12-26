"""The wire format, written from the message definitions and bind.Pack's rules, not from the Blood code that uses
them: a shared mistake in the program would not hide here.

bind.Pack: u8 and bool are one byte; u16, u32, u64 are unsigned LEB128 in its shortest form; i64 is zigzag then the
same; str is its length in bytes and the bytes; a list is its count and the items; Option is 0, or 1 and the value;
a struct is its fields in order; an enum is the position of the variant and then its fields; a pair is its two parts.
A frame is a 32-bit little-endian length and that many bytes.
"""
import struct

LONGEST = 64 * 1024 * 1024
VERSION = 10


class Bad(Exception):
    pass


def put_uv(out, n):
    assert 0 <= n < 1 << 64, n
    while n >= 128:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)


def get_uv(data, at, limit=1 << 64):
    n = shift = 0
    while True:
        if at >= len(data) or shift > 63:
            raise Bad("number")
        b = data[at]
        at += 1
        n |= (b & 127) << shift
        shift += 7
        if b < 128:
            if n >= limit or (b == 0 and shift > 7):
                raise Bad("number")
            return n, at


class Type:
    def __init__(self, put, get):
        self.put, self.get = put, get


def _u(limit):
    return Type(lambda out, v: put_uv(out, v), lambda d, at: get_uv(d, at, limit))


u8 = Type(lambda out, v: out.append(v), lambda d, at: (d[at], at + 1))
boolean = Type(lambda out, v: out.append(1 if v else 0), lambda d, at: (bool(d[at]), at + 1))
u16, u32, u64 = _u(1 << 16), _u(1 << 32), _u(1 << 64)


def _get_i64(d, at):
    n, at = get_uv(d, at)
    return (n >> 1) ^ -(n & 1), at


i64 = Type(lambda out, v: put_uv(out, ((v << 1) ^ (v >> 63)) & (1 << 64) - 1), _get_i64)


def _put_str(out, v):
    b = v.encode()
    put_uv(out, len(b))
    out += b


def _get_str(d, at):
    n, at = get_uv(d, at)
    if at + n > len(d):
        raise Bad("text")
    return bytes(d[at:at + n]).decode(), at + n


text = Type(_put_str, _get_str)


def vec(t):
    def put(out, v):
        put_uv(out, len(v))
        for x in v:
            t.put(out, x)

    def get(d, at):
        n, at = get_uv(d, at)
        if n > len(d):
            raise Bad("count")
        out = []
        for _ in range(n):
            x, at = t.get(d, at)
            out.append(x)
        return out, at
    return Type(put, get)


def opt(t):
    def put(out, v):
        out.append(0 if v is None else 1)
        if v is not None:
            t.put(out, v)

    def get(d, at):
        if d[at] == 0:
            return None, at + 1
        if d[at] != 1:
            raise Bad("option")
        return t.get(d, at + 1)
    return Type(put, get)


def pair(a, b):
    def put(out, v):
        a.put(out, v[0])
        b.put(out, v[1])

    def get(d, at):
        x, at = a.get(d, at)
        y, at = b.get(d, at)
        return (x, y), at
    return Type(put, get)


def record(*fields):
    def put(out, v):
        for name, t in fields:
            t.put(out, v[name])

    def get(d, at):
        out = {}
        for name, t in fields:
            out[name], at = t.get(d, at)
        return out, at
    return Type(put, get)


def enum(*variants):
    """variants: names, or (name, (field, type), ...). A value is {"_": name, field: ..}; a unit may be the name."""
    table = [(v, ()) if isinstance(v, str) else (v[0], v[1:]) for v in variants]

    def put(out, v):
        if isinstance(v, str):
            v = {"_": v}
        for tag, (name, fields) in enumerate(table):
            if name == v["_"]:
                put_uv(out, tag)
                for field, t in fields:
                    t.put(out, v[field])
                return
        raise Bad("no variant " + v["_"])

    def get(d, at):
        tag, at = get_uv(d, at)
        if tag >= len(table):
            raise Bad("variant")
        name, fields = table[tag]
        out = {"_": name}
        for field, t in fields:
            out[field], at = t.get(d, at)
        return out, at
    return Type(put, get)


# core
Addr = record(("space", u16), ("offset", u64))
Loc = record(("offset", u32), ("bits", u16))
Place = enum(("Register", ("loc", Loc)), ("Stack", ("offset", u32)))
Carrier = record(("place", Place), ("bits", u16), ("unread", boolean))
Origin = enum("Inferred", "Library", "Debug", "User")
Signature = record(("params", vec(Carrier)), ("result", opt(Carrier)), ("second", opt(Carrier)), ("variadic", boolean), ("more", boolean),
                   ("stops", boolean), ("kept", vec(Loc)), ("origin", Origin))
Entity = enum("None", ("Function", ("at", Addr)), ("Global", ("at", Addr)), ("Local", ("of", Addr), ("key", u64)),
              ("Place", ("at", Addr)))
TokenKind = enum("Space", "NewLine", "Punctuation", "Keyword", "Type", "Function", "Global", "Local", "Label",
                 "Number", "Text", "Comment", "Address", "Bytes", "Mnemonic", "Register")
Token = record(("text", text), ("kind", TokenKind), ("what", Entity), ("source", u32))
Ref = record(("name", text), ("at", Addr))
Warning = record(("at", Addr), ("text", text))
Code = record(("name", text), ("signature", Signature), ("tokens", vec(Token)), ("refs", vec(Ref)),
              ("warnings", vec(Warning)), ("sources", vec(vec(Addr))))
Outcome = enum(("Code", ("code", Code)), ("Refused", ("reason", text)))
Extent = enum("Nothing", ("Bytes", ("count", u64)), "Text",
              ("Times", ("argument", Place), ("bits", u16), ("sign_extended", boolean), ("scale", u32), ("extra", i64)),
              "Unknown")
Touch = record(("extent", Extent), ("before", boolean))
Counts = enum("No", "Yes", "Unknown")
Apart = record(("read", Touch), ("write", Touch), ("counts", Counts))
Reach = record(("place", Place), ("read", Touch), ("write", Touch), ("counts", Counts),
               ("apart_from_result", opt(Apart)))
KnownFunction = record(("at", Addr), ("name", text), ("signature", opt(Signature)), ("reach", vec(Reach)))
Known = record(("functions", vec(KnownFunction)), ("asked", boolean), ("unseen", boolean))

# proto
Author = enum("User", "Mcp", "Script", "Plugin", "Engine")
Hello = record(("version", u32), ("who", Author))
Edit = enum(("Rename", ("what", Entity), ("name", text)), ("Comment", ("at", Addr), ("text", text)))
Ask = enum(("Open", ("path", text)), "Status", ("Functions", ("filter", text), ("from", u64), ("count", u32)),
           ("Listing", ("from", u64), ("count", u32)), ("At", ("at", Addr)), ("Decompile", ("at", Addr)),
           ("Uses", ("of", Addr)), ("Edit", ("edits", vec(Edit)), ("seen", u64)), ("Undo", ("group", opt(u64))),
           "Redo", ("History", ("from", u64), ("count", u32)), "Watch", "Close")
Request = record(("id", u64), ("ask", Ask))
Status = record(("path", text), ("arch", text), ("version", u64), ("functions", u64), ("lines", u64),
                ("entry", opt(Addr)), ("notes", vec(text)), ("given_up", vec(Addr)))
Reached = enum("Calls", "Pointers", "Outside", "Unclear")
FunctionRow = record(("at", Addr), ("name", text), ("size", u64), ("from", Origin), ("import", boolean), ("reached", Reached))
Line = record(("at", Addr), ("tokens", vec(Token)))
UseKind = enum("Call", "Jump", "Read", "Write", "Address")
Use = record(("at", Addr), ("function", opt(Addr)), ("name", text), ("how", UseKind))
Group = record(("number", u64), ("author", Author), ("edits", vec(Edit)), ("undone", boolean))
Answer = enum(("Status", ("status", Status)), ("Functions", ("total", u64), ("functions", vec(FunctionRow))),
              ("Listing", ("total", u64), ("lines", vec(Line))), ("Position", ("line", u64)),
              ("Decompiled", ("at", Addr), ("version", u64), ("outcome", Outcome), ("comments", vec(pair(Addr, text)))),
              "Working", ("Uses", ("uses", vec(Use))), ("Accepted", ("group", u64), ("version", u64)),
              ("Outdated", ("version", u64)), ("History", ("total", u64), ("groups", vec(Group))), "Done",
              ("Failed", ("why", text)))
Event = enum(("OnDisk", ("version", u64)),
             ("SaveFailed", ("why", text)),
             ("Changed", ("version", u64), ("functions", vec(Addr)), ("everything", boolean)),
             ("Decompiled", ("at", Addr), ("version", u64)), ("Progress", ("done", u64), ("of", u64)))
Message = enum(("Reply", ("id", u64), ("answer", Answer)), ("Event", ("event", Event)))
Job = enum(("Load", ("path", text)), ("Summarise", ("at", Addr), ("known", Known)),
           ("Decompile", ("at", Addr), ("known", Known)), ("Lines", ("from", u64), ("count", u32)))


def pack(t, value):
    out = bytearray()
    t.put(out, value)
    return bytes(out)


def frame(t, value):
    body = pack(t, value)
    return struct.pack("<I", len(body)) + body


def unpack(t, body):
    try:
        value, at = t.get(body, 0)
    except (IndexError, UnicodeDecodeError) as e:
        raise Bad(str(e))
    if at != len(body):
        raise Bad("bytes left over")
    return value
