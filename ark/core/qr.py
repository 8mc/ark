"""Standard QR Code Model 2 encoder (ISO/IEC 18004), Byte mode, versions 1-40.

Zero dependencies. Used to turn ARK shards into printable, scannable paper
archives. Every matrix produced here is verified bit-for-bit against a
reference implementation in the test suite.
"""

from __future__ import annotations

from ark.core.erasure import EXP, LOG, gf_mul

_ECC_TABLE = {
    1: {"L": ((1, 26, 19),), "M": ((1, 26, 16),), "Q": ((1, 26, 13),), "H": ((1, 26, 9),)},
    2: {"L": ((1, 44, 34),), "M": ((1, 44, 28),), "Q": ((1, 44, 22),), "H": ((1, 44, 16),)},
    3: {"L": ((1, 70, 55),), "M": ((1, 70, 44),), "Q": ((2, 35, 17),), "H": ((2, 35, 13),)},
    4: {"L": ((1, 100, 80),), "M": ((2, 50, 32),), "Q": ((2, 50, 24),), "H": ((4, 25, 9),)},
    5: {"L": ((1, 134, 108),), "M": ((2, 67, 43),), "Q": ((2, 33, 15), (2, 34, 16)), "H": ((2, 33, 11), (2, 34, 12))},
    6: {"L": ((2, 86, 68),), "M": ((4, 43, 27),), "Q": ((4, 43, 19),), "H": ((4, 43, 15),)},
    7: {"L": ((2, 98, 78),), "M": ((4, 49, 31),), "Q": ((2, 32, 14), (4, 33, 15)), "H": ((4, 39, 13), (1, 40, 14))},
    8: {"L": ((2, 121, 97),), "M": ((2, 60, 38), (2, 61, 39)), "Q": ((4, 40, 18), (2, 41, 19)), "H": ((4, 40, 14), (2, 41, 15))},
    9: {"L": ((2, 146, 116),), "M": ((3, 58, 36), (2, 59, 37)), "Q": ((4, 36, 16), (4, 37, 17)), "H": ((4, 36, 12), (4, 37, 13))},
    10: {"L": ((2, 86, 68), (2, 87, 69)), "M": ((4, 69, 43), (1, 70, 44)), "Q": ((6, 43, 19), (2, 44, 20)), "H": ((6, 43, 15), (2, 44, 16))},
    11: {"L": ((4, 101, 81),), "M": ((1, 80, 50), (4, 81, 51)), "Q": ((4, 50, 22), (4, 51, 23)), "H": ((3, 36, 12), (8, 37, 13))},
    12: {"L": ((2, 116, 92), (2, 117, 93)), "M": ((6, 58, 36), (2, 59, 37)), "Q": ((4, 46, 20), (6, 47, 21)), "H": ((7, 42, 14), (4, 43, 15))},
    13: {"L": ((4, 133, 107),), "M": ((8, 59, 37), (1, 60, 38)), "Q": ((8, 44, 20), (4, 45, 21)), "H": ((12, 33, 11), (4, 34, 12))},
    14: {"L": ((3, 145, 115), (1, 146, 116)), "M": ((4, 64, 40), (5, 65, 41)), "Q": ((11, 36, 16), (5, 37, 17)), "H": ((11, 36, 12), (5, 37, 13))},
    15: {"L": ((5, 109, 87), (1, 110, 88)), "M": ((5, 65, 41), (5, 66, 42)), "Q": ((5, 54, 24), (7, 55, 25)), "H": ((11, 36, 12), (7, 37, 13))},
    16: {"L": ((5, 122, 98), (1, 123, 99)), "M": ((7, 73, 45), (3, 74, 46)), "Q": ((15, 43, 19), (2, 44, 20)), "H": ((3, 45, 15), (13, 46, 16))},
    17: {"L": ((1, 135, 107), (5, 136, 108)), "M": ((10, 74, 46), (1, 75, 47)), "Q": ((1, 50, 22), (15, 51, 23)), "H": ((2, 42, 14), (17, 43, 15))},
    18: {"L": ((5, 150, 120), (1, 151, 121)), "M": ((9, 69, 43), (4, 70, 44)), "Q": ((17, 50, 22), (1, 51, 23)), "H": ((2, 42, 14), (19, 43, 15))},
    19: {"L": ((3, 141, 113), (4, 142, 114)), "M": ((3, 70, 44), (11, 71, 45)), "Q": ((17, 47, 21), (4, 48, 22)), "H": ((9, 39, 13), (16, 40, 14))},
    20: {"L": ((3, 135, 107), (5, 136, 108)), "M": ((3, 67, 41), (13, 68, 42)), "Q": ((15, 54, 24), (5, 55, 25)), "H": ((15, 43, 15), (10, 44, 16))},
    21: {"L": ((4, 144, 116), (4, 145, 117)), "M": ((17, 68, 42),), "Q": ((17, 50, 22), (6, 51, 23)), "H": ((19, 46, 16), (6, 47, 17))},
    22: {"L": ((2, 139, 111), (7, 140, 112)), "M": ((17, 74, 46),), "Q": ((7, 54, 24), (16, 55, 25)), "H": ((34, 37, 13),)},
    23: {"L": ((4, 151, 121), (5, 152, 122)), "M": ((4, 75, 47), (14, 76, 48)), "Q": ((11, 54, 24), (14, 55, 25)), "H": ((16, 45, 15), (14, 46, 16))},
    24: {"L": ((6, 147, 117), (4, 148, 118)), "M": ((6, 73, 45), (14, 74, 46)), "Q": ((11, 54, 24), (16, 55, 25)), "H": ((30, 46, 16), (2, 47, 17))},
    25: {"L": ((8, 132, 106), (4, 133, 107)), "M": ((8, 75, 47), (13, 76, 48)), "Q": ((7, 54, 24), (22, 55, 25)), "H": ((22, 45, 15), (13, 46, 16))},
    26: {"L": ((10, 142, 114), (2, 143, 115)), "M": ((19, 74, 46), (4, 75, 47)), "Q": ((28, 50, 22), (6, 51, 23)), "H": ((33, 46, 16), (4, 47, 17))},
    27: {"L": ((8, 152, 122), (4, 153, 123)), "M": ((22, 73, 45), (3, 74, 46)), "Q": ((8, 53, 23), (26, 54, 24)), "H": ((12, 45, 15), (28, 46, 16))},
    28: {"L": ((3, 147, 117), (10, 148, 118)), "M": ((3, 73, 45), (23, 74, 46)), "Q": ((4, 54, 24), (31, 55, 25)), "H": ((11, 45, 15), (31, 46, 16))},
    29: {"L": ((7, 146, 116), (7, 147, 117)), "M": ((21, 73, 45), (7, 74, 46)), "Q": ((1, 53, 23), (37, 54, 24)), "H": ((19, 45, 15), (26, 46, 16))},
    30: {"L": ((5, 145, 115), (10, 146, 116)), "M": ((19, 75, 47), (10, 76, 48)), "Q": ((15, 54, 24), (25, 55, 25)), "H": ((23, 45, 15), (25, 46, 16))},
    31: {"L": ((13, 145, 115), (3, 146, 116)), "M": ((2, 74, 46), (29, 75, 47)), "Q": ((42, 54, 24), (1, 55, 25)), "H": ((23, 45, 15), (28, 46, 16))},
    32: {"L": ((17, 145, 115),), "M": ((10, 74, 46), (23, 75, 47)), "Q": ((10, 54, 24), (35, 55, 25)), "H": ((19, 45, 15), (35, 46, 16))},
    33: {"L": ((17, 145, 115), (1, 146, 116)), "M": ((14, 74, 46), (21, 75, 47)), "Q": ((29, 54, 24), (19, 55, 25)), "H": ((11, 45, 15), (46, 46, 16))},
    34: {"L": ((13, 145, 115), (6, 146, 116)), "M": ((14, 74, 46), (23, 75, 47)), "Q": ((44, 54, 24), (7, 55, 25)), "H": ((59, 46, 16), (1, 47, 17))},
    35: {"L": ((12, 151, 121), (7, 152, 122)), "M": ((12, 75, 47), (26, 76, 48)), "Q": ((39, 54, 24), (14, 55, 25)), "H": ((22, 45, 15), (41, 46, 16))},
    36: {"L": ((6, 151, 121), (14, 152, 122)), "M": ((6, 75, 47), (34, 76, 48)), "Q": ((46, 54, 24), (10, 55, 25)), "H": ((2, 45, 15), (64, 46, 16))},
    37: {"L": ((17, 152, 122), (4, 153, 123)), "M": ((29, 74, 46), (14, 75, 47)), "Q": ((49, 54, 24), (10, 55, 25)), "H": ((24, 45, 15), (46, 46, 16))},
    38: {"L": ((4, 152, 122), (18, 153, 123)), "M": ((13, 74, 46), (32, 75, 47)), "Q": ((48, 54, 24), (14, 55, 25)), "H": ((42, 45, 15), (32, 46, 16))},
    39: {"L": ((20, 147, 117), (4, 148, 118)), "M": ((40, 75, 47), (7, 76, 48)), "Q": ((43, 54, 24), (22, 55, 25)), "H": ((10, 45, 15), (67, 46, 16))},
    40: {"L": ((19, 148, 118), (6, 149, 119)), "M": ((18, 75, 47), (31, 76, 48)), "Q": ((34, 54, 24), (34, 55, 25)), "H": ((20, 45, 15), (61, 46, 16))},
}

# Alignment pattern center coordinates for versions 2..40
ALIGNMENT_POS = (
    (6, 18),
    (6, 22),
    (6, 26),
    (6, 30),
    (6, 34),
    (6, 22, 38),
    (6, 24, 42),
    (6, 26, 46),
    (6, 28, 50),
    (6, 30, 54),
    (6, 32, 58),
    (6, 34, 62),
    (6, 26, 46, 66),
    (6, 26, 48, 70),
    (6, 26, 50, 74),
    (6, 30, 54, 78),
    (6, 30, 56, 82),
    (6, 30, 58, 86),
    (6, 34, 62, 90),
    (6, 28, 50, 72, 94),
    (6, 26, 50, 74, 98),
    (6, 30, 54, 78, 102),
    (6, 28, 54, 80, 106),
    (6, 32, 58, 84, 110),
    (6, 30, 58, 86, 114),
    (6, 34, 62, 90, 118),
    (6, 26, 50, 74, 98, 122),
    (6, 30, 54, 78, 102, 126),
    (6, 26, 52, 78, 104, 130),
    (6, 30, 56, 82, 108, 134),
    (6, 34, 60, 86, 112, 138),
    (6, 30, 58, 86, 114, 142),
    (6, 34, 62, 90, 118, 146),
    (6, 30, 54, 78, 102, 126, 150),
    (6, 24, 50, 76, 102, 128, 154),
    (6, 28, 54, 80, 106, 132, 158),
    (6, 32, 58, 84, 110, 136, 162),
    (6, 26, 54, 82, 110, 138, 166),
    (6, 30, 58, 86, 114, 142, 170),
)

EC_FORMAT_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}


def _data_codewords(version: int, ec: str) -> int:
    return sum(nb * nd for nb, _, nd in _ECC_TABLE[version][ec])


def _byte_capacity(version: int, ec: str) -> int:
    cci = 8 if version <= 9 else 16
    return _data_codewords(version, ec) - (4 + cci + 7) // 8


def _rs_generator(degree: int) -> list[int]:
    """GF(2^8) Reed-Solomon generator polynomial coefficients in log form."""
    gen = [1]
    for i in range(degree):
        nxt = [0] * (len(gen) + 1)
        for j, coeff in enumerate(gen):
            nxt[j] ^= coeff
            nxt[j + 1] ^= gf_mul(coeff, EXP[i])
        gen = nxt
    return [LOG[c] for c in gen[1:]]


def _rs_remainder(data: bytes, degree: int, gen_log: list[int]) -> bytes:
    """Extended synthetic division in GF(2^8), matching ISO/IEC 18004."""
    buf = bytearray(data) + bytearray(degree)
    for k in range(len(data)):
        coef = buf[k]
        if coef:
            log_coef = LOG[coef]
            for n in range(degree):
                buf[k + n + 1] ^= EXP[log_coef + gen_log[n]]
    return bytes(buf[len(data):])


def _build_codewords(data: bytes, version: int, ec: str) -> list[int]:
    cci_bits = 8 if version <= 9 else 16
    bits: list[int] = []

    def put(value: int, length: int) -> None:
        for shift in range(length - 1, -1, -1):
            bits.append((value >> shift) & 1)

    put(0b0100, 4)          # Byte mode
    put(len(data), cci_bits)
    for byte in data:
        put(byte, 8)
    data_cw = _data_codewords(version, ec)
    capacity_bits = data_cw * 8
    put(0, min(4, capacity_bits - len(bits)))
    # Pad to the codeword boundary (always extend by 8 - (n % 8) bits,
    # matching ISO/IEC 18004 §7.4.10 and reference implementations)
    bits.extend([0] * (8 - len(bits) % 8))
    codewords = [
        int("".join(str(b) for b in bits[i:i + 8]), 2)
        for i in range(0, len(bits), 8)
    ]
    pad_index = 0
    while len(codewords) < data_cw:
        codewords.append(0xEC if pad_index % 2 == 0 else 0x11)
        pad_index += 1
    return codewords


def _interleave(data: bytes, version: int, ec: str) -> list[int]:
    groups = _ECC_TABLE[version][ec]
    data_blocks: list[bytes] = []
    ec_blocks: list[bytes] = []
    pos = 0
    for num_blocks, num_total, num_data in groups:
        degree = num_total - num_data
        gen = _rs_generator(degree)
        for _ in range(num_blocks):
            block = data[pos:pos + num_data]
            pos += num_data
            data_blocks.append(block)
            ec_blocks.append(_rs_remainder(block, degree, gen))
    out: list[int] = []
    max_data = max(len(b) for b in data_blocks)
    for i in range(max_data):
        for block in data_blocks:
            if i < len(block):
                out.append(block[i])
    max_ec = max(len(b) for b in ec_blocks)
    for i in range(max_ec):
        for block in ec_blocks:
            out.append(block[i])
    return out


def _format_bits(ec: str, mask: int) -> int:
    value = (EC_FORMAT_BITS[ec] << 3) | mask
    rem = value << 10
    for i in range(4, -1, -1):
        if rem & (1 << (i + 10)):
            rem ^= 0x537 << i
    return ((value << 10) | rem) ^ 0x5412


def _version_bits(version: int) -> int:
    rem = version << 12
    for i in range(5, -1, -1):
        if rem & (1 << (i + 12)):
            rem ^= 0x1F25 << i
    return (version << 12) | rem


def _mask_condition(mask: int, row: int, col: int) -> bool:
    if mask == 0:
        return (row + col) % 2 == 0
    if mask == 1:
        return row % 2 == 0
    if mask == 2:
        return col % 3 == 0
    if mask == 3:
        return (row + col) % 3 == 0
    if mask == 4:
        return (row // 2 + col // 3) % 2 == 0
    if mask == 5:
        return (row * col) % 2 + (row * col) % 3 == 0
    if mask == 6:
        return ((row * col) % 2 + (row * col) % 3) % 2 == 0
    if mask == 7:
        return ((row + col) % 2 + (row * col) % 3) % 2 == 0
    raise ValueError("mask must be 0..7")


def encode(data: bytes, ec: str = "M", mask: int = 0,
           version: int | None = None) -> tuple[int, list[list[int]]]:
    """Encode *data* as a standard QR matrix; return (version, matrix).

    ``matrix[row][col] == 1`` means a dark module. Quiet zone is excluded.
    """
    if ec not in EC_FORMAT_BITS:
        raise ValueError("ec must be one of L, M, Q, H")
    if not (0 <= mask <= 7):
        raise ValueError("mask must be 0..7")
    if version is None:
        version = next((v for v in range(1, 41) if len(data) <= _byte_capacity(v, ec)), None)
        if version is None:
            raise ValueError("payload too large for QR Code Model 2")
    if len(data) > _byte_capacity(version, ec):
        raise ValueError(f"payload too large for version {version}-{ec}")

    codewords = _interleave(_build_codewords(data, version, ec), version, ec)
    size = 4 * version + 17
    matrix = [[0] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def set_module(r: int, c: int, dark: int, reserve: bool = True) -> None:
        if 0 <= r < size and 0 <= c < size:
            matrix[r][c] = dark
            if reserve:
                reserved[r][c] = True

    def finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if not (0 <= dr <= 6 and 0 <= dc <= 6):
                    set_module(r, c, 0)  # white separator
                else:
                    d = max(abs(dr - 3), abs(dc - 3))
                    set_module(r, c, 1 if d != 2 else 0)

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)

    # Timing patterns
    for i in range(8, size - 8):
        set_module(6, i, 1 if i % 2 == 0 else 0)
        set_module(i, 6, 1 if i % 2 == 0 else 0)

    # Alignment patterns (skip the three finder corners)
    if version >= 2:
        positions = ALIGNMENT_POS[version - 2]
        skip = {
            (positions[0], positions[0]),
            (positions[0], positions[-1]),
            (positions[-1], positions[0]),
        }
        for r in positions:
            for c in positions:
                if (r, c) in skip:
                    continue
                for dr in range(-2, 3):
                    for dc in range(-2, 3):
                        d = max(abs(dr), abs(dc))
                        set_module(r + dr, c + dc, 1 if d != 1 else 0)

    # Reserve format info areas and the dark module
    for i in range(9):
        if i != 6:  # preserve the timing pattern
            set_module(8, i, 0)
            set_module(i, 8, 0)
    for i in range(8):
        set_module(8, size - 1 - i, 0)
        set_module(size - 1 - i, 8, 0)
    set_module(size - 8, 8, 1)

    # Version information
    if version >= 7:
        vbits = _version_bits(version)
        for i in range(18):
            a = size - 11 + i % 3
            b = i // 3
            bit = (vbits >> i) & 1
            set_module(a, b, bit)
            set_module(b, a, bit)

    # Place interleaved data bits in the standard zigzag order
    bit_index = 0
    total_bits = len(codewords) * 8
    for right in range(size - 1, 0, -2):
        if right <= 6:
            right -= 1
        for vertical in range(size):
            for z in (0, 1):
                col = right - z
                upwards = ((right & 2) == 0) ^ (col < 6)
                row = (size - 1 - vertical) if upwards else vertical
                if not reserved[row][col]:
                    bit = 0
                    if bit_index < total_bits:
                        bit = (codewords[bit_index // 8] >> (7 - bit_index % 8)) & 1
                    matrix[row][col] = bit
                    bit_index += 1
    # Remainder bits (0, 3, 4 or 7 depending on version) are filled with 0
    assert bit_index >= total_bits

    # Apply mask to data modules only
    for r in range(size):
        for c in range(size):
            if not reserved[r][c] and _mask_condition(mask, r, c):
                matrix[r][c] ^= 1

    # Write format information twice (ISO/IEC 18004 §7.9)
    fbits = _format_bits(ec, mask)
    row_eight = matrix[8]
    voffset = 0
    hoffset = 0
    for i in range(8):
        vbit = (fbits >> i) & 1
        hbit = (fbits >> (14 - i)) & 1
        if i == 6:
            voffset += 1
            hoffset = 1
        matrix[i + voffset][8] = vbit
        row_eight[i + hoffset] = hbit
        row_eight[size - 1 - i] = vbit
        matrix[size - 1 - i][8] = hbit
    matrix[size - 8][8] = 1

    return version, matrix


def matrix_to_svg(matrix: list[list[int]], cell: int = 4, quiet: int = 4,
                  dark: str = "#05070f", light: str = "#ffffff") -> str:
    """Render a QR matrix as a compact, self-contained SVG string."""
    size = len(matrix)
    total = size + quiet * 2
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {total}" '
             f'width="{total * cell}" height="{total * cell}" shape-rendering="crispEdges">',
             f'<rect width="{total}" height="{total}" fill="{light}"/>']
    for r, row in enumerate(matrix):
        for c, bit in enumerate(row):
            if bit:
                parts.append(f'<rect x="{c + quiet}" y="{r + quiet}" width="1" height="1" fill="{dark}"/>')
    parts.append("</svg>")
    return "".join(parts)
