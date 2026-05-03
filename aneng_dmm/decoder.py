import logging
from typing import Union, List, Dict, Any

logger = logging.getLogger(__name__)

XOR_KEY_STR = "41 21 73 55 a2 c1 32 71 66 aa 3b d0 e2 a8 33 14 20 21 aa bb"
XOR_KEY = [int(x, 16) for x in XOR_KEY_STR.split()]


def str2hexarray(string: str) -> List[int]:
    array = string.split(" ")
    return [int(x, 16) for x in array if x]  # handle potential extra spaces


def bytewise_XOR(array: List[int], xorkey: List[int]) -> List[str]:
    decoded_array = []
    # Use the length of the shorter array to avoid index out of range
    length = min(len(array), len(xorkey))
    for x in range(length):
        value = array[x] ^ xorkey[x]  # Bytewyse XOR operation
        formatted = "0x{0:0{1}X}".format(value, 2)  # format to 2 digits hex
        decoded_array.append(formatted)
    return decoded_array


def hex2bin(array: List[str]) -> List[str]:
    bits_from_hex = []
    for x in range(len(array)):
        # convert to binary
        bits_from_hex.append(bin(int(array[x], base=16)).lstrip("0b").zfill(8))
    return bits_from_hex


def flip_bits(array: List[str]) -> List[str]:
    inverted_bits = []
    for x in range(len(array)):
        inverted_bits.append(array[x][::-1])  # reverse binary
    return inverted_bits


def array2str(array: List[str]) -> str:
    return "".join(array)


def display_decoder(string: str) -> Union[float, str]:
    digits_orig = {
        "1111101": 0,
        "0000101": 1,
        "1011011": 2,
        "0011111": 3,
        "0100111": 4,
        "0111110": 5,
        "1111110": 6,
        "0010101": 7,
        "1111111": 8,
        "0111111": 9,
        "1110111": "A",
        "1001100": "u",
        "1101010": "t",
        "1001110": "o",
        "1101000": "L",
        "1111010": "E",
        "1110010": "F",
        "0000000": " ",
        "0000010": "-",
    }

    groups = []  # separate string in groups of 8
    for x in range(0, len(string), 8):
        groups.append(string[x : x + 8])

    number = ""
    # Process groups if they exist and have enough length
    if not groups:
        return ""

    for x in range(len(groups)):
        # Ensure the group is long enough to have index 1 onwards
        if len(groups[x]) < 2:
            continue

        if x == 0 and groups[0][0] == "1":
            number += "-"

        if x > 0 and groups[x][0] == "1":
            number += "."

        # Check if the pattern exists in our map
        pattern = groups[x][1:]
        if pattern in digits_orig:
            number += str(digits_orig[pattern])
        else:
            # Fallback or ignore? Original code would crash or keyerror
            # We'll treat unknown as space for safety or pass
            pass

    try:
        return float(number)
    except:
        return number


def binary2icons(string: str, typeID: str) -> List[str]:
    icons = []
    if typeID == "11":
        icons = [
            "LowBattery",
            "Delta",
            "BT",
            "BUZ",
            "HOLD",
            "ºF",
            "ºC",
            "DIODE",
            "MAX",
            "MIN",
            "%",
            "AC",
            "F",
            "u(F)",
            "m(F)",
            "n(F)",
            "Hz",
            "ohm",
            "K(ohm)",
            "M(ohm)",
            "V",
            "m(V)",
            "DC",
            "A",
            "AUTO",
            "?7",
            "u(A)",
            "m(A)",
            "?8",
            "?9",
            "?10",
            "?11",
        ]

    elif typeID == "10":
        # Small-DMM (Aneng V05B, BSIDE ZT-5B, etc.) - 10 byte protocol
        icons = [
            "HOLD",
            "Batt",
            " ",
            " ",
            "4c",
            "4d",
            "4f",
            "4g",
            "u",
            "A",
            "DIODE",
            "F",
            "AC",
            "DC",
            "V",
            "n",
            "ºC",
            "ºF",
            "Hz",
            "M(ohm)",
            "m",
            "K(ohm)",
            "ohm",
        ]

    elif typeID == "01":
        # Clamp-DMM (Aneng ST207, BSIDE ZT-5BQ, etc.) - 10 byte protocol
        icons = [
            "?1",
            "HOLD",
            "FLASH",
            "BUZ",
            " ",
            " ",
            " ",
            " ",
            "NANO",
            "V",
            "DC",
            "AC",
            "F",
            "DIODE",
            "A",
            "u(F)",
            "ohm",
            "K(ohm)",
            "M(ohm)",
            " ",
            "Hz",
            "ºF",
            "ºC",
        ]
    else:
        # Unknown typeID, return empty or generic
        logger.warning(f"Unknown typeID: {typeID}")
        return []

    icons_array = []
    # Ensure string length doesn't exceed icons list length
    limit = min(len(string), len(icons))
    for x in range(limit):
        if string[x] == "1":
            icons_array.append(icons[x])

    return icons_array


def binary2info(string: str) -> Dict[str, Any]:
    if len(string) < 80:
        logger.debug(f"binary2info: string too short ({len(string)} bits, need >=80)")
        return {}

    typeID = string[16:18]
    display_number = display_decoder(string[28:60])

    # 10-byte protocol (80 bits): types "01" (Clamp-DMM), "10" (Small-DMM)
    # 11-byte protocol (88 bits): type "11" (Big-DMM)
    # Icons are at bits 24-27 + bits 60..end
    icon_bits = string[24:28] + string[60:]
    icons = binary2icons(icon_bits, typeID)

    obj = {
        "typeID": typeID,
        "display": display_number,
        "value_type": type(display_number).__name__,
        "icons": icons,
    }
    return obj


def decode(data: Union[str, List[int], bytes, bytearray]) -> Dict[str, Any]:
    encoded_array = []

    if isinstance(data, str):
        encoded_array = str2hexarray(data)
    elif isinstance(data, list):
        encoded_array = data
    elif isinstance(data, (bytes, bytearray)):
        encoded_array = list(data)
    else:
        raise ValueError("Invalid input type. Expected str, list, bytes, or bytearray.")

    logger.debug(
        f"decode: input {len(encoded_array)} bytes, XOR key {len(XOR_KEY)} bytes"
    )
    xordecoded = bytewise_XOR(encoded_array, XOR_KEY)
    logger.debug(f"decode: after XOR: {xordecoded}")
    binary = hex2bin(xordecoded)
    flipped = flip_bits(binary)
    result = array2str(flipped)
    logger.debug(f"decode: binary string ({len(result)} bits): {result}")
    obj = binary2info(result)
    return obj
