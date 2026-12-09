# Printers print images; layout belongs to consumers

A printer prints numpy images onto the loaded media and does nothing else to them. It doesn't lay out labels: text, fonts and QR codes are drawn by the consumer, which hands the printer finished images. It doesn't convert images either. Each printer lists the image kinds it accepts (bilevel, grayscale, colour), each kind has one array layout, and an image of a kind the printer doesn't list is refused before anything is sent, never thresholded, dithered or reduced to grey. Rows run across the media, with row 0 at the top of the printable area, so an image shorter than the printable height sits at the top and the consumer decides where its content goes. A printer reports its loaded media, including the printable height in dots, and its resolution, so the consumer can size an image before printing.

Label layout is where consumers differ most: what goes on a sample label, at what size, with which QR code settings, is a lab decision that changes with each project. Text and QR rendering also need Pillow, fonts and a QR library, none of which a device API needs.

## Considered Options

- **A `print_label(text, qr)` helper**: convenient for the first consumer, but it fixes one layout in the library, needs Pillow, fonts and a QR library, and every new label design becomes a library change.
- **Accepting any array or a Pillow image and converting it**: thresholding or dithering is a choice with visible results, especially for QR codes, whose modules must land on whole dots. The consumer can see and control it; the library would hide it.
- **Centring images shorter than the printable height**: Brother's software and the prototype centre them, but the consumer then has to know the printable height to predict where its content lands. Aligning to the top makes row 0 the first printable dot on every printer.

## Consequences

- Each consumer that prints labels carries its own layout code, or a shared layout package outside this one.
- `docs/printers.md` documents the image kinds and their layout, and lists image conversion under what the library deliberately doesn't do.
- The grayscale and colour layouts are defined before any driver uses them. A later printer that needs another layout adds a kind rather than changing one.
