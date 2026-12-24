"""The one place the plugin touches VISA. Drivers reach it as ``link.open_link(address)`` and
``link.list_resources()``, so tests replace both with a scripted instrument. PyVISA is imported
here, inside the functions, so nothing else in the plugin needs a VISA backend."""

TIMEOUT_MS = 3000


class VisaLink:
    """``write``, ``query``, ``read`` and ``close`` over one PyVISA resource."""

    def __init__(self, resource):
        self._resource = resource

    def write(self, command):
        self._resource.write(command)

    def query(self, command):
        return str(self._resource.query(command)).strip()

    def read(self):
        return str(self._resource.read()).strip()

    def close(self):
        self._resource.close()


def open_link(address):
    """Open the instrument at ``address`` (any VISA address, as typed or from ``discover``)."""
    import pyvisa

    resource = pyvisa.ResourceManager().open_resource(address)
    resource.timeout = TIMEOUT_MS
    if not str(address).upper().startswith("GPIB"):
        resource.read_termination = "\n"
        resource.write_termination = "\n"
    return VisaLink(resource)


def list_resources():
    """The GPIB instruments VISA sees, as addresses; none when there is no VISA backend."""
    import pyvisa

    try:
        manager = pyvisa.ResourceManager()
    except (ValueError, OSError):
        return []  # no backend to ask: nothing to find, and nothing to wait for
    if type(getattr(manager, "visalib", None)).__module__.startswith("pyvisa_py"):
        # its own list asks every interface, and the network one waits a second for answers
        from pyvisa import constants, rname
        from pyvisa_py.sessions import Session

        gpib = Session.get_session_class(constants.InterfaceType.gpib, "INSTR")
        return list(rname.filter(gpib.list_resources(), "GPIB?*::INSTR"))
    return list(manager.list_resources("GPIB?*::INSTR"))
