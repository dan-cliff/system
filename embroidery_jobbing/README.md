# Embroidery Jobbing

Embroidery work orders, a `.pes` design library and machine management, with a
live progress monitor for each stitch out.

## How it fits together

| Menu | What it holds |
| --- | --- |
| **Jobs** | Work orders: customer, product, pieces, item colour/sizes, placement, stabiliser, hoop, design, machine and instructions. **Send to Machine** sends the design for the next piece. |
| **Jobs › Stitch Outs** | One record per piece sent to a machine, with its progress, ETA and event/error log. |
| **Designs** | Brother `.pes` files. Stitch count, thread colours, size, trims and a stitch preview are read from the file on upload. Or upload a PNG, JPG or SVG picture and it is digitised into a `.pes` (see below). |
| **Machines** | Each machine (model, needles, speed, hoops, connection) with its live status. The kanban view is the machine floor at a glance. Add more machines as the business grows. |
| **Configuration** | Status Boards, Machine Models (Brother PR1060W included), Hoops & Frames, Placements, Stabilisers and Thread Types. |
| **IoT Interfaces › Nodes** | The Raspberry Pis (Nodes) Embroidery uses: *Embroidery Bridges* beside the machines and *Embroidery Wall Displays* on TVs. |

The **Progress** tab on a job, machine or stitch out shows the progress bar,
stitch and colour reached, time stitching, time remaining, ETA and recent
events. It refreshes every few seconds while a stitch out is open. Operators
can Start, Pause, Report a Problem, Mark Done or Cancel from it.

The ETA uses the speed measured from the machine's reports once it has 30
seconds of stitching. Before that, or when the machine sends no live data, it
uses the machine's **Running Speed** and **Colour Change Time**.

## Threads

Tick **Includes Threads** on a product category (Inventory or Sales ›
Configuration › Product Categories). Its products get an **Advanced
Details** tab with:

* **Thread Manufacturer**: a company contact (an Account when Advanced
  Accounts' Embroidery option is on).
* **Thread Name**: the maker's name or number for the colour.
* **Thread Colour**: a hex code such as `#FF5A6E`, shown as a swatch; click
  the swatch to pick a colour instead. Codes are stored as `#rrggbb`.
* **Thread Type**: from **Embroidery › Configuration › Thread Types**
  (Polyester, Rayon, Cotton, Metallic and Bobbin to start with).

The tab shows whenever any section on it does. Another module can add a
section by extending `product.template._compute_show_advanced_details`.

## Digitising artwork

Upload a PNG, JPG or SVG as a design's **Artwork to Digitise** and save: it
is turned into a `.pes` design file straight away (`lib/digitise.py`):

1. The picture is drawn at the **Stitched Width** (and at most the **Max
   Height**), 0.2 mm per pixel. SVG shapes, paths, transforms, `<use>`,
   styles and gradients are drawn by `lib/svg.py`; text in an SVG must be
   converted to outlines first.
2. **Remove Background** drops transparent pixels or, for a picture with no
   transparency, the colour around the edge (white inside the design stays).
3. Each colour is matched to the nearest **thread product** (CIEDE2000
   colour difference), optionally only one manufacturer's or some thread
   types. Up to **Max Thread Colours** are kept; smaller areas join the
   colour they look most like. With no thread products, Brother's palette
   is used.
4. Each colour, largest first, is stitched as a tatami fill: an underlay at
   right angles, then rows at the **Fill Row Spacing** and **Fill Angle**,
   with tie-in, tie-off and trims between areas.

The **Thread Colours** tab then shows each colour's thread product, the
artwork colour it stands for and the **Colour Difference** (green under 5,
amber up to 10, red above). Pick another thread on a line and the `.pes` is
rewritten with it. Change a setting, or click **Digitise Again**, to
digitise again. Uploading a `.pes` over it replaces the artwork.

Digitised files are PES version 6 with the real thread colours, names,
numbers and brands, so the machine and Embrilliance show the threads used.
Areas become fills: fine lines and small lettering are best checked in the
preview and tidied in Embrilliance.

## Name templates and lettering fonts

**Lettering fonts** (Configuration › Lettering Fonts) are Embrilliance `.bx`
keyboard fonts made from stitch files, the "BX fonts" embroidery font shops
sell. Upload one and its letters are read out of it (`lib/bx.py`):

- each letter's character comes from the name of the stitch file it was
  made from ("Upper A 3 Inch.pes" is `A`, "Bonus Dollar" is `$`), the way
  Embrilliance maps them; open a letter to correct it;
- **Font Size** is the middle height of the capitals, as digitised;
  **Letter Spacing** and **Space Width** set the gaps;
- each letter's **Drop Below Baseline** comes from the font (the tail of a
  g or y) and can be corrected too;
- the font's licence terms are kept on its **Licence** tab.

Embrilliance's own outline fonts (the `.bf` fonts inside its product
installers, e.g. PatchArtist) have no stitches and are refused, as are
`.be` working files.

A **name template** is a design with **Name Template** ticked and one or
more **Text Fields**. Each field has a label (e.g. Name), a sample text, a
font, a **Letter Height** (of the capitals; 0 keeps the font's size), an
optional **Fit Within Width**, an alignment, a place measured from the
middle of the template (**Across**, **Up**, **Rotation** anticlockwise), a
thread, and optionally a **Fill Behind the Text**: a tatami fill covering
the letters and a margin around them, with the insides of letters filled,
like a patch. Text is stitched before the template's own stitches unless
**Stitch Before the Template** is unticked. The template's own stitches
come from its `.pes` file or artwork; leave both out for text only. Its
picture shows the sample text.

**New Design from Template** (or picking a **Template** on a design)
shows an input for each text field. Type the name and save: the design's
`.pes` file is rebuilt with the name stitched in, with the threads of the
text and the template's colour lines. Change the text to rebuild it;
**Apply Template Again** rebuilds it after the template was changed.

The file downloads as `.pes`, which goes to the machine and opens in
Embrilliance for review. Odoo cannot write Embrilliance's `.be` working
files: their design data is encrypted.

Letters are stitched as digitised, scaled to the size asked for: fonts
stitch best within about 20% of their own size.

## Getting a design to the machine

Each machine has a **Connection**:

* **Manual**: the operator downloads the `.pes` file from the job (USB stick
  or Brother's software) and presses Start / Mark Done in Odoo. The progress
  is estimated from the time spent stitching. This needs nothing installed.
* **Bridge: copy to a folder**: the machine's bridge Node saves the design
  into a folder, such as a USB stick plugged into the Node (`/media/*/*`
  uses whichever stick is mounted) or a shared network folder.
* **Bridge: simulator**: the bridge pretends to stitch the design and reports
  live progress, colour changes and a thread break. Use it to try the whole
  flow before the machine arrives.

Brother doesn't publish an API for the PR-series machines, so live stitch
counts from a real PR1060W need a driver written against whatever the
machine exposes on the network once it is here. The bridge is built for
that: a driver subclasses `Driver` in
`node_programs/embroidery_bridge/embroidery_bridge.py`, and its `tick()`
returns the same progress reports the simulator sends. Once released, it
reaches the bridge Nodes over the air.

## Nodes (IoT Interfaces)

Odoo is hosted outside the workshop network, so it can't reach the machines
or the TVs. Embroidery uses two kinds of **Node** (a Raspberry Pi on the
workshop network), set up in the **IoT Interfaces** app:

* **Embroidery Bridge** (beside the machines): collects the designs sent
  from Odoo, delivers them to its machines and reports the stitch-out
  progress back. Choose it as the **Bridge Node** on each machine.
* **Embroidery Wall Display** (plugged into a TV, with Raspberry Pi OS with
  desktop): shows its **Status Board** full screen.

To add one, go to **IoT Interfaces › Nodes › Embroidery Bridges** (or
**Embroidery Wall Displays**), create the Node and click **Pair Node**,
then run the command it shows on the Pi. The same command builds every
Node. After that the Node keeps its own rolling key and takes program
updates over the air. See the IoT Interfaces README for security, updates
and GitHub.

Both programs ship with this module in `node_programs/` and appear under
**IoT Interfaces › Configuration › Programs**:

* `embroidery_bridge`: the bridge program and its driver settings
  (`config.json`).
* `embroidery_display`: `setup.sh`, which installs Chromium and opens the
  board full screen when the desktop starts, and `kiosk.sh`.

## Machine status boards on a TV

A **Status Board** (**Configuration › Status Boards**) sets what a wall
screen shows:

* **Machines**: which ones, in order (empty means all), and whether
  offline machines are shown.
* **Layout**: a grid of machine cards, a list with one row per machine, or
  one machine at a time (rotating, with a strip showing every machine's
  status). Also the number of columns, dark or light theme, text size,
  refresh interval and time zone.
* **What is shown**: heading, logo, clock and date, status summary; the
  current job, customer, product and pieces, assigned person and design
  preview; progress bar, stitch count, current thread colour, time
  remaining and ETA, and errors; and the machine's next jobs.

**Preview** opens the board in the browser.

An **Embroidery Wall Display** Node shows one board. Change its board, or
anything on the board, and the screen updates within a few seconds.
**Reload Screen** on the Node makes it reload the page. Chromium on the
Node opens the Node agent's local address, which signs its requests to
Odoo, so the screen needs no Odoo login and its address holds no secret.

## API

Every route is signed by the Node agent (IoT Interfaces) and allows only
its role.

Embroidery Bridge:

* `POST /embroidery/bridge/v1/poll`, with
  `{"version": "...", "machines": [{"id": 1, "online": true, "message": "..."}]}`.
  It returns the bridge's machines, the `queued` stitch outs to deliver and
  the `open` stitch outs (`{id: state}`).
* `GET /embroidery/bridge/v1/stitchout/<id>/file` returns the `.pes` file.
* `POST /embroidery/bridge/v1/stitchout/<id>/report`, with any of
  `status` (`sent`, `stitching`, `paused`, `error`, `done`, `cancelled`),
  `stitch`, `color` (1 = first colour), `speed` (stitches per minute),
  `message`, `error_code`, and
  `events: [{"type": "info" | "error" | "color_change" | ..., "message", "code", "stitch"}]`.

Embroidery Wall Display:

* `GET /embroidery/node/v1/display/page` returns the status page.
* `GET /embroidery/node/v1/display/data.json` returns what the page shows.
* `GET /embroidery/node/v1/display/design/<id>` returns a design preview.
