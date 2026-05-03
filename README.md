# Aneng/Zotec Bluetooth DMM Library

A Python library for reading data from Aneng, Zotec, BSIDE, and OYI Bluetooth multimeters via BLE (Bluetooth Low Energy).

This is a refactored and modernized version of the original scripts, designed to be easily integrated into other Python projects as a module.

## Supported Devices
- Aneng AN9002
- Zotec ZT-5566
- BSIDE ZT-300AB
- OYI-360
- And likely other rebrands using the same chipset.

## Protocols
Decodes data from:
- 11 Byte protocol (Tested)
- 10 Byte protocol (Implementation based on specs, untested)

## Installation

### From Source
To install the library directly from this repository:

```bash
pip install .
```

### For Development
If you want to edit the library code:

```bash
pip install -e .
```

## Usage

### Basic Example

The library provides a high-level `DMMClient` class that handles scanning, connecting, and parsing data.

```python
import asyncio
from aneng_dmm import DMMClient

def handle_data(data):
    """Callback function to process incoming data"""
    print(f"Reading: {data['display']} {data['value_type']}")
    print(f"Icons: {data['icons']}")

async def main():
    # Context manager handles connection and disconnection automatically
    # By default, it looks for a device named "Bluetooth DMM"
    async with DMMClient() as client:
        client.register_callback(handle_data)
        
        await client.start_listening()
        
        print("Listening for data... Press Ctrl+C to stop.")
        # Keep the script running
        await asyncio.sleep(60)

if __name__ == "__main__":
    asyncio.run(main())
```

### Connect to a Specific Address

If you have multiple devices or automatic scanning is too slow, you can specify the MAC address directly:

```python
async with DMMClient(address="A5:C3:F2:11:22:33") as client:
    # ...
```

## Data Structure

The callback function receives a dictionary with the following structure:

```python
{
    "typeID": "11",              # Protocol type ID
    "display": 220.5,            # The numeric value on the display (float or string)
    "value_type": "float",       # Python type of the value
    "icons": ["AC", "V", "AUTO"] # List of active icons/indicators
}
```

## Credits
Based on the reverse engineering work and original scripts by [@ludwich66](https://github.com/ludwich66).
