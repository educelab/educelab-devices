# EduceLab Devices

The basis for every hardware-interfacing project at EduceLab: Python APIs for the lab's imaging hardware. Device APIs are consumed and wrapped by applications (e.g. `pgs-scan`) but never depend on them.

## Language

**Device**:
A physical unit that owns a connection to the host and the open/close lifecycle of that connection. A device offers one or more roles (e.g. a turntable that also has a built-in light).
_Avoid_: Controller, driver, component

**Consumer**:
An application or script that uses devices from this package, possibly wrapping them for its own framework.
_Avoid_: Client, app

**Simulated device**:
A device implementation with no hardware behind it that behaves like the real one for testing and development.
_Avoid_: Mock, fake, virtual device

**Lab board**:
A controller board whose firmware is maintained in this repository and follows the lab firmware protocol (ADR 0004), whatever role it offers and whoever designed the hardware. Today the MISHA panels and the XLC2, both lights.
_Avoid_: Controller, Arduino, serial device

### Roles

**Camera**:
A role that acquires images from a single sensor. A camera captures either frames or camera files, depending on what the hardware natively produces.

**Frame**:
A decoded pixel array captured by a camera, with its capture metadata.
_Avoid_: Image (ambiguous with camera file)

**Preview**:
A camera state, entered and left explicitly, in which the camera delivers fresh images for framing a shot and judging focus, at its own resolution and pixel format unless the caller asks for a region or a smaller size. Preview images are never captures.
_Avoid_: Live view, viewfinder

**Preview region**:
The part of the sensor a preview shows, given as fractions of the sensor's width and height. A camera may round a requested region to one it can deliver, and reports the region it actually used.
_Avoid_: Zoom area, ROI (except for the GenICam mechanism)

**Setting**:
A named, adjustable device parameter (e.g. a camera's exposure time or a stage's speed) with a range or set of choices and a current value, whose type it takes on. Canonical camera settings (e.g. `exposure_time`) mean the same thing on every camera; all others use the camera's native name.

**Auto**:
A setting's value meaning the library chooses it, by a rule that setting documents (e.g. the fastest frame rate the exposure allows). The setting reads Auto while the library is choosing.
_Avoid_: A camera's own automatic mode (e.g. `ExposureAuto`), which keeps its native name

**Focus drive**:
A role offered by some cameras that moves the lens focus in signed, relative steps toward near or far. A focus drive can detect its physical limits but cannot report an absolute position.

**Camera file**:
An encoded file exactly as a camera produced it (e.g. a NEF raw or a JPEG), held in memory until a consumer saves it. One capture may produce several camera files.
_Avoid_: Raw, capture file

**Rig**:
A consumer-defined group of devices used together (e.g. four cameras capturing simultaneously). Rigs belong to consumers, not to this package.

**Light**:
A role that emits illumination through one or more channels.
_Avoid_: Light controller, LED board

**Channel**:
One independently addressable emitter of a light, identified by a string ID and described by its kind (monochromatic or RGB) and, optionally, its wavelength. A channel's level is a fraction from 0 (off) to 1 (full). One channel may drive several physical LED groups.
_Avoid_: Band (except for a MISHA panel's spectral bands)

**Exclusive light**:
A light that can light only one channel at a time; lighting one turns off the others. Every other light is independent.

**LED set**:
Which LEDs are fitted to a MISHA panel's 16 positions, which decides its bands. A panel's firmware is built for its LED set, and each LED set has its own driver class (ADR 0011). An unqualified "MISHA" means the original LED set: 16 bands from 365 nm to 940 nm.
_Avoid_: Variant, model, layout (that's the PCB layout)

**VIS-NIR panel**:
A MISHA panel with the VIS-NIR LED set: bands from 420 nm to 940 nm, a 1040 nm band, and a white working light, in place of the original set's three ultraviolet bands.
_Avoid_: IR panel, NIR MISHA, IR1050 variant

**Stage**:
A role that positions something along one or more axes.
_Avoid_: Motor, motion controller, gantry (except for the specific X-Carve device)

**Axis**:
One degree of freedom of a stage, either linear (millimetres) or rotary (degrees), with limits and, for rotary axes, optional wrapping. Positions are always in machine coordinates.

**Homing**:
Establishing a stage's reference position from the hardware (e.g. driving to limit switches). Homing is always an explicit request and never a side effect of connecting. Stages without a hardware reference (e.g. the Foldio360) do not home.
_Avoid_: Origin (a consumer-side offset, not part of a stage)

**Hub**:
A role that switches power to a set of USB ports, typically to reset hung devices.

**Printer**:
A role that prints images onto the loaded media, in batches, cutting after each image or only at the end, with or without cut marks between images. Each printer lists the image kinds it accepts. A printer never lays out labels; its images come from consumers (ADR 0010).
_Avoid_: Label maker, label printer (except when naming a model)

**Media**:
What a printer prints on, as loaded: its kind (e.g. laminated tape), its width, and its printable height in dots. Continuous media take their length from the image.
_Avoid_: Tape (except for a tape printer's own media), paper, cassette, cartridge

**Batch**:
The images one call to a printer prints, in order, with one cut option.
_Avoid_: Job (the unit of a printer's protocol), copies

**Image kind**:
How an image's pixels say what to print: bilevel (ink or none), grayscale, or colour. Each kind has one array layout, and a printer lists the kinds it accepts.
_Avoid_: Mode, colour depth
