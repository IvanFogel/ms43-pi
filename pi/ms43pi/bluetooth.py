"""BlueZ Classic profile and headless pairing agent. No TCP listener."""
import logging
import socket
import threading
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

from .wire import UUID

BLUEZ = "org.bluez"
PROFILE = "org.bluez.Profile1"
AGENT = "org.bluez.Agent1"
PROPS = "org.freedesktop.DBus.Properties"
ADAPTER = "org.bluez.Adapter1"


class Rejected(dbus.DBusException):
    _dbus_error_name = "org.bluez.Error.Rejected"


class Agent(dbus.service.Object):
    def __init__(self, bus, radio):
        super().__init__(bus, "/net/ms43pi/agent")
        self.radio = radio

    @dbus.service.method(AGENT, in_signature="", out_signature="")
    def Release(self):
        self.radio.registered = False

    @dbus.service.method(AGENT, in_signature="o", out_signature="")
    def RequestAuthorization(self, device):
        if not self.radio.can_pair():
            raise Rejected("Pairing window closed")

    @dbus.service.method(AGENT, in_signature="ou", out_signature="")
    def RequestConfirmation(self, device, passkey):
        self.RequestAuthorization(device)

    @dbus.service.method(AGENT, in_signature="os", out_signature="")
    def AuthorizeService(self, device, uuid):
        if str(uuid).lower() != UUID:
            raise Rejected("Unsupported service")

    @dbus.service.method(AGENT, in_signature="", out_signature="")
    def Cancel(self):
        pass


class Profile(dbus.service.Object):
    def __init__(self, bus, radio):
        super().__init__(bus, "/net/ms43pi/profile")
        self.radio = radio
        self.streams = {}

    @dbus.service.method(PROFILE, in_signature="oha{sv}", out_signature="")
    def NewConnection(self, device, fd, properties):
        stream = socket.socket(fileno=fd.take())
        self.RequestDisconnection(device)
        self.streams[device] = stream

        def serve():
            try:
                self.radio.server.serve(stream, lambda: GLib.idle_add(self.radio.paired))
            finally:
                GLib.idle_add(self.forget, device, stream)
        threading.Thread(target=serve, daemon=True).start()

    def forget(self, device, stream):
        if self.streams.get(device) is stream:
            del self.streams[device]
        return False

    @dbus.service.method(PROFILE, in_signature="o", out_signature="")
    def RequestDisconnection(self, device):
        stream = self.streams.pop(device, None)
        if stream is not None:
            try:
                stream.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            stream.close()

    @dbus.service.method(PROFILE, in_signature="", out_signature="")
    def Release(self):
        self.radio.registered = False
        for device in list(self.streams):
            self.RequestDisconnection(device)


class Radio:
    def __init__(self, server, name):
        DBusGMainLoop(set_as_default=True)
        self.bus = dbus.SystemBus()
        self.server = server
        self.name = name
        self.profile, self.agent = Profile(self.bus, self), Agent(self.bus, self)
        self.registered = False
        self.adapter = None
        self.window = None
        self.bus.add_signal_receiver(self.changed, signal_name="NameOwnerChanged",
                                     dbus_interface="org.freedesktop.DBus", arg0=BLUEZ)

    def changed(self, *args):
        self.registered = False
        self.adapter = None

    def can_pair(self):
        return self.window is not None and time.monotonic() < self.window

    def paired(self):
        self.window = 0
        self.refresh()
        return False

    def interface(self, path, iface):
        return dbus.Interface(self.bus.get_object(BLUEZ, path, introspect=False), iface)

    def refresh(self):
        try:
            if not self.bus.name_has_owner(BLUEZ):
                return True
            if not self.registered:
                manager = self.interface("/org/bluez", "org.bluez.ProfileManager1")
                agent = self.interface("/org/bluez", "org.bluez.AgentManager1")
                try:
                    agent.RegisterAgent(self.agent, "NoInputNoOutput")
                except dbus.DBusException as exc:
                    if exc.get_dbus_name() != "org.bluez.Error.AlreadyExists":
                        raise
                agent.RequestDefaultAgent(self.agent)
                try:
                    manager.RegisterProfile(self.profile, UUID, dbus.Dictionary({
                        "Role": "server", "Name": "MS43 Pi", "Channel": dbus.UInt16(17),
                        "RequireAuthentication": dbus.Boolean(True),
                        "RequireAuthorization": dbus.Boolean(False)}, signature="sv"))
                except dbus.DBusException as exc:
                    if exc.get_dbus_name() != "org.bluez.Error.AlreadyExists":
                        raise
                self.registered = True
            managed = self.interface("/", "org.freedesktop.DBus.ObjectManager").GetManagedObjects()
            path = next((p for p, obj in managed.items() if ADAPTER in obj), None)
            if path:
                if self.window is None:
                    self.window = time.monotonic() + 180
                props = self.interface(path, PROPS)
                available = self.can_pair()
                for key, value in (("Powered", dbus.Boolean(True)), ("Alias", self.name),
                                   ("Pairable", dbus.Boolean(available)),
                                   ("Discoverable", dbus.Boolean(available))):
                    if managed[path][ADAPTER].get(key) != value:
                        props.Set(ADAPTER, key, value, signature="ssv")
                self.adapter = path
        except dbus.DBusException as exc:
            logging.warning("Bluetooth unavailable: %s", exc.get_dbus_name())
        return True

    def run(self):
        self.refresh()
        GLib.timeout_add_seconds(5, self.refresh)
        GLib.MainLoop().run()
