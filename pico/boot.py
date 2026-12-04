# boot.py for the Raspberry Pi Pico "hands" (CircuitPython 9).
#
# This runs once when the Pico powers up, before code.py. It tells the computer the Pico is plugged into
# that the Pico is two things at once:
#   1. a normal USB keyboard (the one adafruit_hid already knows), and
#   2. an ABSOLUTE mouse: instead of "move 5 pixels left" it says "put the pointer at this spot", where
#      0,0 is the top-left corner of the screen and 32767,32767 is the bottom-right. adafruit_hid's own Mouse
#      only does relative moves, so the description of this mouse (the "report descriptor") is written here.
#
# Changes to this file only take effect after the Pico is unplugged and plugged back in (or reset).
# The Pi talks to the Pico over wires on GP0/GP1 (a UART), not over USB, so nothing USB-serial is set up here.

import usb_hid

ABS_MOUSE_ID = 4      # report ID: any number not used by the keyboard (1); code.py finds the mouse by its usage

# What one mouse report looks like, 6 bytes after the report ID:
#   1 byte  buttons (bit 0 left, bit 1 right, bit 2 middle)
#   2 bytes X, 0..32767, little-endian
#   2 bytes Y, 0..32767, little-endian
#   1 byte  wheel, -127..127 (relative: how many clicks to scroll)
ABS_MOUSE_DESCRIPTOR = bytes((
    0x05, 0x01,              # Usage Page (Generic Desktop)
    0x09, 0x02,              # Usage (Mouse)
    0xA1, 0x01,              # Collection (Application)
    0x09, 0x01,              #   Usage (Pointer)
    0xA1, 0x00,              #   Collection (Physical)
    0x85, ABS_MOUSE_ID,      #     Report ID
    0x05, 0x09,              #     Usage Page (Buttons)
    0x19, 0x01,              #     Usage Minimum (button 1)
    0x29, 0x03,              #     Usage Maximum (button 3)
    0x15, 0x00,              #     Logical Minimum (0)
    0x25, 0x01,              #     Logical Maximum (1)
    0x95, 0x03,              #     Report Count (3 buttons)
    0x75, 0x01,              #     Report Size (1 bit each)
    0x81, 0x02,              #     Input (Data, Variable, Absolute)
    0x95, 0x01,              #     Report Count (1)
    0x75, 0x05,              #     Report Size (5 bits of padding)
    0x81, 0x03,              #     Input (Constant)
    0x05, 0x01,              #     Usage Page (Generic Desktop)
    0x09, 0x30,              #     Usage (X)
    0x09, 0x31,              #     Usage (Y)
    0x15, 0x00,              #     Logical Minimum (0)
    0x26, 0xFF, 0x7F,        #     Logical Maximum (32767)
    0x75, 0x10,              #     Report Size (16 bits)
    0x95, 0x02,              #     Report Count (2: X and Y)
    0x81, 0x02,              #     Input (Data, Variable, Absolute)
    0x09, 0x38,              #     Usage (Wheel)
    0x15, 0x81,              #     Logical Minimum (-127)
    0x25, 0x7F,              #     Logical Maximum (127)
    0x75, 0x08,              #     Report Size (8 bits)
    0x95, 0x01,              #     Report Count (1)
    0x81, 0x06,              #     Input (Data, Variable, Relative)
    0xC0,                    #   End Collection
    0xC0,                    # End Collection
))

abs_mouse = usb_hid.Device(
    report_descriptor=ABS_MOUSE_DESCRIPTOR,
    usage_page=0x01,         # Generic Desktop
    usage=0x02,              # Mouse
    report_ids=(ABS_MOUSE_ID,),
    in_report_lengths=(6,),
    out_report_lengths=(0,),
)

usb_hid.enable((usb_hid.Device.KEYBOARD, abs_mouse))
