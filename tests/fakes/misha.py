"""An emulation of the MISHA firmware's serial protocol, for either LED set."""

IDENTITY = "MISHA LED Panels,1.1,2.0.0"
VISNIR_IDENTITY = "MISHA LED Panels (VIS-NIR),1.1,2.1.0"

# Band keys each LED set accepts: wavelengths in nm, or a word.
BANDS: dict[str, tuple[int | str, ...]] = {
    "original": (
        365, 385, 395, 420, 450, 470, 500, 530,
        560, 590, 615, 630, 660, 730, 850, 940,
    ),
    "visnir": (
        420, 450, 470, 500, 530, 560, 590, 615,
        630, 660, 730, 850, 940, 1040, "WHITE",
    ),
}  # fmt: skip
IDENTITIES = {"original": IDENTITY, "visnir": VISNIR_IDENTITY}


class MishaFirmware:
    """Answers commands the way MISHA firmware 2.0.0 and 2.1.0 do.

    Pass an instance as a `ScriptedSerial` responder. ``led_set`` is
    ``"original"`` or ``"visnir"``. ``lit`` is the lit band key (a wavelength,
    or ``"WHITE"``) and intensity in percent, ``(0, 0)`` when all are off.
    """

    def __init__(self, led_set: str = "original", identity: str | None = None) -> None:
        self.bands = BANDS[led_set]
        self.identity = identity or IDENTITIES[led_set]
        self.lit: tuple[int | str, int] = (0, 0)

    def __call__(self, line: str) -> list[str]:
        if line.upper() == "ID" or line == "?":
            return [self.identity]
        if line.upper() == "STATE":
            return [f"OK {self.lit[0]},{self.lit[1]}"]
        if line.upper() == "OFF":
            self.lit = (0, 0)
            return ["OK"]
        key_text, _, intensity = line.partition(",")
        key = self._key(key_text)
        if key is None or not _is_number(intensity):
            return ["ERR invalid command"]
        percent = int(intensity)
        if percent > 100:
            return ["ERR intensity out of range"]
        if key == 0:
            self.lit = (0, 0)
        elif key not in self.bands:
            return ["ERR unknown wavelength"]
        elif percent > 0:
            self.lit = (key, percent)
        elif self.lit[0] == key:
            self.lit = (0, 0)
        return ["OK"]

    def _key(self, text: str) -> int | str | None:
        """A number, or a word band of this LED set; None if it's neither."""
        if _is_number(text):
            return int(text)
        words = [band for band in self.bands if isinstance(band, str)]
        return next((w for w in words if w.casefold() == text.strip().casefold()), None)


def _is_number(text: str) -> bool:
    text = text.strip()
    return 0 < len(text) <= 4 and text.isdigit()
