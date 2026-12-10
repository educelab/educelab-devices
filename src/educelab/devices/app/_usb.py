"""The USB devices the shipped udev rules cover.

``setup check`` uses this table to find attached devices the current user
can't open, and a test keeps the rules file in step with it.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class KnownDevice:
    """A USB vendor, or one product of a vendor, that the lab uses.

    Attributes:
        vendor_id: Four lowercase hex digits.
        product_id: Four lowercase hex digits, or None for every product.
        name: Who makes it, as shown to the user.
        backends: The backends that open it, by their ``discover`` names.
    """

    vendor_id: str
    product_id: str | None
    name: str
    backends: tuple[str, ...]

    def matches(self, vendor_id: str, product_id: str) -> bool:
        return vendor_id.lower() == self.vendor_id and (
            self.product_id is None or product_id.lower() == self.product_id
        )


_GENICAM = ("spinnaker", "aravis", "gentl")

KNOWN_DEVICES: tuple[KnownDevice, ...] = (
    KnownDevice("1e10", None, "FLIR", _GENICAM),
    KnownDevice("1409", None, "IDS", ("aravis", "gentl")),
    # Aravis's other USB3 Vision vendors.
    KnownDevice("2676", None, "Basler", ("aravis", "gentl")),
    KnownDevice("199e", None, "The Imaging Source", ("aravis", "gentl")),
    KnownDevice("2ba2", None, "Daheng", ("aravis", "gentl")),
    KnownDevice("2e03", None, "Dahua", ("aravis", "gentl")),
    KnownDevice("1421", None, "Omron Sentech", ("aravis", "gentl")),
    KnownDevice("2bdf", None, "Hikrobot", ("aravis", "gentl")),
    KnownDevice("24ff", None, "Acroname", ("acroname",)),
    KnownDevice("04b0", None, "Nikon", ("gphoto2",)),
    # Brother also makes scanners and other printers.
    KnownDevice("04f9", "2019", "Brother PT-1950/1960", ("ptouch",)),
)


def known_device(vendor_id: str, product_id: str) -> KnownDevice | None:
    """The entry for a device's IDs, or None if the lab doesn't use it."""
    return next((d for d in KNOWN_DEVICES if d.matches(vendor_id, product_id)), None)
