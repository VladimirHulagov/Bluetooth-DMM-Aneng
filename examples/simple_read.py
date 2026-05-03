import asyncio
import logging
from aneng_dmm import DMMClient

# Configure logging to see output
logging.basicConfig(level=logging.DEBUG)


def handle_data(data):
    print(f"Reading: {data.get('display')} {data.get('icons')}")


async def main():
    # Use context manager for automatic connection/disconnection
    async with DMMClient() as client:
        # Register callback
        client.register_callback(handle_data)

        # Start listening
        await client.start_listening()

        print("Listening for 10 seconds...")
        await asyncio.sleep(10)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
