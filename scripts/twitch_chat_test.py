import socket
import ssl
import json
import getpass
import datetime
import re
import time

# ---------------- CONFIGURATION ----------------

SERVER = "irc.chat.twitch.tv"
PORT = 6697

CHANNEL = input("Twitch channel to monitor: ").strip().lower()
USERNAME = input("Your Twitch username: ").strip().lower()
TOKEN = getpass.getpass("Access token: ").strip()

# ---------------- FILE SETUP ----------------

filename = f"{CHANNEL}_chat"

text_file = open(filename + ".txt", "a", encoding="utf-8")
json_file = open(filename + ".jsonl", "a", encoding="utf-8")

message_count = 0


def parse_tags(tag_string):
    tags = {}

    for item in tag_string.split(";"):
        if "=" in item:
            key, value = item.split("=", 1)

            value = (
                value.replace(r"\s", " ")
                     .replace(r"\:", ";")
                     .replace(r"\\", "\\")
                     .replace(r"\r", "\r")
                     .replace(r"\n", "\n")
            )

            tags[key] = value

    return tags


# ---------------- CONNECT ----------------

print(f"\nConnecting to Twitch chat: #{CHANNEL}")

sock = ssl.create_default_context().wrap_socket(
    socket.create_connection((SERVER, PORT)),
    server_hostname=SERVER
)

sock.settimeout(5)

def send(command):
    sock.sendall((command + "\r\n").encode("utf-8"))

# Authenticate FIRST
send(f"PASS oauth:{TOKEN.removeprefix('oauth:')}")
send(f"NICK {USERNAME}")

# Request metadata
send("CAP REQ :twitch.tv/tags twitch.tv/commands")

buffer = ""
authenticated = False
joined = False

print("Waiting for Twitch authentication...")

while not joined:
    try:
        data = sock.recv(4096)

        if not data:
            raise ConnectionError(
                "Twitch closed the connection during login."
            )

        buffer += data.decode("utf-8", errors="replace")

        while "\r\n" in buffer:
            line, buffer = buffer.split("\r\n", 1)

            if line.startswith("PING"):
                send("PONG :tmi.twitch.tv")
                continue

            # Don't print credentials or PASS commands
            if "NOTICE" in line:
                print("TWITCH NOTICE:", line)

                if "Login authentication failed" in line:
                    raise ConnectionError(
                        "Authentication failed. Check token and username."
                    )

            if " 001 " in line:
                authenticated = True
                print("Authentication successful!")

                send(f"JOIN #{CHANNEL}")

            if " 366 " in line:
                joined = True
                print(f"Successfully joined #{CHANNEL}!")

            if " 4" in line[:20] and not authenticated:
                print("TWITCH RESPONSE:", line)

    except socket.timeout:
        continue

print("\nCollecting messages. Press CTRL+C to stop.\n")


# ---------------- COLLECT MESSAGES ----------------

buffer = ""

try:
    while True:

        try:
            data = sock.recv(4096)

            if not data:
                print("CONNECTION CLOSED BY TWITCH")
                print("Messages collected so far:", message_count)
                break

            buffer += data.decode("utf-8", errors="replace")

        except socket.timeout:
            continue

        while "\r\n" in buffer:

            line, buffer = buffer.split("\r\n", 1)
            print("IRC:", line)

            if line.startswith("PING"):
                send("PONG :tmi.twitch.tv")
                continue

            if "Login authentication failed" in line:
                print("Authentication failed. Check your token.")
                raise SystemExit

            if "PRIVMSG" not in line:
                continue

            tags = {}

            if line.startswith("@"):
                tag_string, line = line[1:].split(" ", 1)
                tags = parse_tags(tag_string)

            match = re.match(
                r":([^!]+)!.* PRIVMSG #[^ ]+ :(.*)",
                line
            )

            if not match:
                continue

            username = tags.get("display-name", match.group(1))
            message = match.group(2)

            timestamp_ms = tags.get("tmi-sent-ts")

            if timestamp_ms and timestamp_ms.isdigit():
                timestamp = datetime.datetime.fromtimestamp(
                    int(timestamp_ms) / 1000,
                    datetime.timezone.utc
                ).isoformat()
            else:
                timestamp = datetime.datetime.now(
                    datetime.timezone.utc
                ).isoformat()

            record = {
                "timestamp": timestamp,
                "username": username,
                "user_id": tags.get("user-id"),
                "message": message,
                "message_id": tags.get("id"),
                "badges": tags.get("badges"),
                "channel": CHANNEL
            }

            # Save JSON
            json_file.write(json.dumps(record, ensure_ascii=False) + "\n")
            json_file.flush()

            # Save readable text
            output = f"[{timestamp}] {username}: {message}"

            text_file.write(output + "\n")
            text_file.flush()

            message_count += 1

            print(output)

except KeyboardInterrupt:
    print("\n\nStopping collection...")

finally:
    text_file.close()
    json_file.close()
    sock.close()

    print(f"\nCollected {message_count} messages.")
    print(f"Saved: {filename}.txt")
    print(f"Saved: {filename}.jsonl")

