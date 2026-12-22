"""Read the active slide list from PowerPoint 97–2003 (MS-PPT §§2.3, 2.4, 2.9).

Follow the current edit's persist directory. Scanning the whole stream for text
would also include deleted slides, notes and older revisions.
"""
import io
import struct

from harness import require


def _u32(data, pos=0):
    return struct.unpack_from("<I", data, pos)[0]


def _record(data, offset, expected=None):
    flags, kind, length = struct.unpack_from("<HHI", data, offset)
    end = offset + 8 + length
    require(end <= len(data) and (expected is None or kind == expected), "PPTのレコードが不正です。")
    return flags, kind, data[offset + 8:end]


def _children(data):
    pos = 0
    while pos < len(data):
        record = _record(data, pos)
        yield record
        pos += 8 + len(record[2])


def _directory(data, edit):
    offsets, visited = {}, set()
    document = None
    upper = len(data)
    while edit:
        require(edit not in visited and edit < upper and len(visited) < 1024, "PPTの編集履歴が不正です。")
        visited.add(edit)
        _, _, atom = _record(data, edit, 0x0FF5)  # UserEditAtom
        if document is None:
            document = _u32(atom, 16)
        directory = _u32(atom, 12)
        require(directory < edit and _u32(atom, 8) < edit, "PPTの編集履歴が不正です。")
        _, _, entries = _record(data, directory, 0x1772)  # PersistDirectoryAtom
        require(directory + 8 + len(entries) <= edit, "PPTの編集履歴が不正です。")
        upper = directory
        pos = 0
        while pos < len(entries):
            word = _u32(entries, pos)
            pos += 4
            first, count = word & 0xFFFFF, word >> 20
            for index in range(count):
                offsets.setdefault(first + index, _u32(entries, pos))
                pos += 4
        edit = _u32(atom, 8)
    return offsets, offsets[document]


def _texts(data, depth=0):
    require(depth < 40, "PPTの階層が深すぎます。")
    for flags, kind, body in _children(data):
        if kind in (0x0FA0, 0x0FA8):
            yield bytes(body).decode("utf-16le" if kind == 0x0FA0 else "latin1")
        elif flags & 15 == 15 or kind == 0xF00D:  # Container or OfficeArtClientTextbox
            yield from _texts(body, depth + 1)


def slides(raw):
    import olefile

    with olefile.OleFileIO(io.BytesIO(raw)) as ole:
        current = ole.openstream("Current User").read()
        require(_u32(current, 12) == 0xE391C05F, "暗号化されたPPTには対応していません。")
        data = memoryview(ole.openstream("PowerPoint Document").read())
    offsets, document = _directory(data, _u32(current, 16))
    _, _, root = _record(data, document, 0x03E8)
    seen = set()
    for flags, kind, body in _children(root):
        if kind != 0x0FF0 or flags >> 4 != 0:  # Skip master and notes lists.
            continue
        number = 0
        for _, tag, value in _children(body):
            if tag == 0x03F3:  # SlidePersistAtom
                if number:
                    yield number, parts
                number += 1
                offset = offsets[_u32(value)]
                require(offset not in seen, "PPTのスライドが重複しています。")
                seen.add(offset)
                _, _, slide = _record(data, offset, 0x03EE)
                parts = list(_texts(slide))
            elif number and tag in (0x0FA0, 0x0FA8):
                parts.append(bytes(value).decode("utf-16le" if tag == 0x0FA0 else "latin1"))
        if number:
            yield number, parts
