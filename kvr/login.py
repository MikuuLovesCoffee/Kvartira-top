"""Log in the account that reads groups. Run it by hand on the server, once:

    cd /opt/kvrbot/current && sudo -u kvrbot /opt/kvrbot/venv/bin/python -m kvr.login

It asks for the API id and hash (my.telegram.org), the phone number, the code from Telegram and the cloud password if there is one.
Nothing is sent anywhere except to Telegram. The running bot notices the login within a minute."""
import asyncio
import getpass
import json
import os
import time

from telethon import TelegramClient

SERVER = "/var/lib/kvrbot"


async def main():
    folder = os.environ.get("READER_DIR") or (SERVER if os.path.isdir(SERVER) else ".")
    os.umask(0o077)  # only this user can read the login files
    api_id, api_hash = int(input("API id: ").strip()), getpass.getpass("API hash (not shown): ").strip()
    session = f"reader-{int(time.time())}"
    client = TelegramClient(os.path.join(folder, session), api_id, api_hash, receive_updates=False, device_model="Kvartira Top reader")
    await client.start(phone=lambda: input("Phone number (+998...): ").strip(), code_callback=lambda: input("Code from Telegram: ").strip(),
                       password=lambda: getpass.getpass("Cloud password (not shown): "))
    me = await client.get_me()
    await client.disconnect()
    path = os.path.join(folder, "reader.json")
    with open(path + ".new", "w") as f:
        json.dump({"session": session, "api_id": api_id, "api_hash": api_hash}, f)
    os.replace(path + ".new", path)
    print(f"Done: {me.first_name}. The bot starts reading groups within a minute.")


if __name__ == "__main__":
    asyncio.run(main())
