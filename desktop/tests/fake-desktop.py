#!/usr/bin/env python3
"""fake-desktop.py - a stand-in for the desktop's list of windows, for the tests.

Usage: fake-desktop.py SOCKET LOG WINDOW...

Listens on SOCKET the way the desktop does and speaks the part of Wayland
that personal-os-tasks uses: the registry, wl_display.sync, a seat, and wlr
foreign toplevel management (list windows, put away, call back). Every
request about a window is written to LOG, one line each.

A WINDOW is APP_ID:TITLE:STATE, STATE being shown, away (put away) or front
(the one in use); a fourth part ":stubborn" makes a window that ignores
being put away. Any number of programs may connect at once; all of them
are told when a window changes. Ends when it is killed, or after two
minutes.
"""

import os
import select
import socket
import struct
import sys
import time

FIRST_SERVER_ID = 0xff000000
OFFERED = [(1, "wl_compositor", 5), (2, "wl_seat", 5), (3, "zwlr_foreign_toplevel_manager_v1", 3),
           (4, "xdg_wm_base", 6)]


def text(words):
    raw = words.encode() + b"\0"
    return struct.pack("<I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


class Client:
    def __init__(self, sock, number):
        self.sock, self.number = sock, number
        self.data = b""
        self.kind = {1: "display"}
        self.handles = {}               # window index -> this client's object number for it
        self.manager = 0

    def send(self, target, opcode, body=b""):
        self.sock.sendall(struct.pack("<IHH", target, opcode, 8 + len(body)) + body)


class Desktop:
    def __init__(self, path, log, specs):
        self.log = log
        self.windows = []
        for spec in specs:
            part = spec.split(":")
            self.windows.append({"app_id": part[0], "title": part[1], "minimized": part[2] == "away",
                                 "active": part[2] == "front", "stubborn": len(part) > 3 and part[3] == "stubborn"})
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(path)
        self.listener.listen(8)
        self.clients = []
        self.count = 0

    def note(self, words):
        with open(self.log, "a", encoding="utf-8") as handle:
            handle.write(words + "\n")

    def say_state(self, client, index):
        window = self.windows[index]
        states = ([1] if window["minimized"] else []) + ([2] if window["active"] else [])
        handle = client.handles[index]
        client.send(handle, 4, struct.pack("<I", 4 * len(states)) + struct.pack("<%dI" % len(states), *states))
        client.send(handle, 5)

    def tell_everyone(self, index):
        for client in list(self.clients):
            if index in client.handles:
                try:
                    self.say_state(client, index)
                except OSError:
                    self.drop(client)

    def drop(self, client):
        if client in self.clients:
            self.clients.remove(client)
            client.sock.close()

    def request(self, client, target, opcode, body):
        kind = client.kind.get(target)
        if kind == "display" and opcode == 0:           # sync
            (callback,) = struct.unpack_from("<I", body)
            client.send(callback, 0, struct.pack("<I", 0))
            client.send(1, 1, struct.pack("<I", callback))
        elif kind == "display" and opcode == 1:         # get_registry
            (registry,) = struct.unpack_from("<I", body)
            client.kind[registry] = "registry"
            for name, interface, version in OFFERED:
                client.send(registry, 0, struct.pack("<I", name) + text(interface) + struct.pack("<I", version))
        elif kind == "registry" and opcode == 0:        # bind
            (length,) = struct.unpack_from("<I", body, 4)
            interface = body[8:8 + length - 1].decode()
            (number,) = struct.unpack_from("<I", body, 8 + ((length + 3) & ~3) + 4)
            client.kind[number] = interface
            if interface == "wl_seat":
                client.send(number, 0, struct.pack("<I", 3))                    # capabilities
            elif interface == "zwlr_foreign_toplevel_manager_v1":
                client.manager = number
                for index, window in enumerate(self.windows):
                    handle = FIRST_SERVER_ID + index
                    client.handles[index] = handle
                    client.kind[handle] = "window"
                    client.send(number, 0, struct.pack("<I", handle))           # toplevel
                    client.send(handle, 0, text(window["title"]))
                    client.send(handle, 1, text(window["app_id"]))
                    self.say_state(client, index)
        elif kind == "window":
            index = target - FIRST_SERVER_ID
            window = self.windows[index]
            word = {0: "set_maximized", 2: "set_minimized", 3: "unset_minimized", 4: "activate", 7: "destroy"}.get(
                opcode, "request %d" % opcode)
            self.note("client %d: %s %s" % (client.number, word, window["app_id"]))
            if opcode == 2 and not window["stubborn"]:
                window["minimized"], window["active"] = True, False
            elif opcode == 3:
                window["minimized"] = False
            elif opcode == 4:
                for other in self.windows:
                    other["active"] = False
                window["minimized"], window["active"] = False, True
                for other in range(len(self.windows)):
                    if other != index:
                        self.tell_everyone(other)
            if opcode in (2, 3, 4):
                self.tell_everyone(index)

    def serve(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            ready = select.select([self.listener] + [client.sock for client in self.clients], [], [], 0.5)[0]
            for sock in ready:
                if sock is self.listener:
                    self.count += 1
                    self.clients.append(Client(self.listener.accept()[0], self.count))
                    continue
                client = next((client for client in self.clients if client.sock is sock), None)
                if client is None:
                    continue
                try:
                    chunk = sock.recv(65536)
                except OSError:
                    chunk = b""
                if not chunk:
                    self.drop(client)
                    continue
                client.data += chunk
                while len(client.data) >= 8:
                    target, opcode, size = struct.unpack_from("<IHH", client.data)
                    if size < 8 or len(client.data) < size:
                        break
                    body, client.data = client.data[8:size], client.data[size:]
                    try:
                        self.request(client, target, opcode, body)
                    except OSError:
                        self.drop(client)
                        break


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__.strip())
    if os.path.exists(sys.argv[1]):
        os.unlink(sys.argv[1])
    Desktop(sys.argv[1], sys.argv[2], sys.argv[3:]).serve(120)
