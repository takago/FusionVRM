import asyncio, wave, sys
import websockets
async def main():
    with wave.open(sys.argv[1],'rb') as f:
        assert (f.getnchannels(),f.getsampwidth(),f.getframerate())==(1,2,24000), '24kHz mono PCM16 WAV required'
        async with websockets.connect('ws://127.0.0.1:17869/audio') as ws:
            while b:=f.readframes(480):
                await ws.send(b);await asyncio.sleep(len(b)/48000)
asyncio.run(main())
