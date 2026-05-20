from os import environ

import cocotb

from cocotb_usb.harness import get_harness
from cocotb_usb.device import UsbDevice

DESCRIPTOR_FILE = environ['TARGET_CONFIG']

DEVICE_ADDRESS = 5
model = UsbDevice(DESCRIPTOR_FILE)


@cocotb.test()
async def test_enumeration_w10(dut):
    harness = get_harness(dut)
    harness.max_packet_size = model.deviceDescriptor.bMaxPacketSize0
    await harness.reset()
    await harness.connect()
    await harness.wait(1e3, units="us")

    await harness.port_reset(10e3)
    await harness.connect()
    await harness.wait(1e3, units="us")
    # After waiting (bus inactivity) let's start with SOF
    await harness.host_send_sof(0x01)
    await harness.get_device_descriptor(length=0x40,
                                        response=model.deviceDescriptor.get())
    await harness.port_reset(1e3)
    await harness.connect()
    await harness.wait(1e3, units="us")
    # After waiting (bus inactivity) let's start with SOF
    await harness.host_send_sof(0x02)

    await harness.set_device_address(DEVICE_ADDRESS)
    # There is a longish recovery period after setting address, so let's send
    # a SOF to make sure DUT doesn't suspend
    await harness.host_send_sof(0x03)
    await harness.get_device_descriptor(response=model.deviceDescriptor.get())
    await harness.get_configuration_descriptor(
        length=0xFF, response=model.configDescriptor[1].get())

    # Get device qualifier - for USB 2.0 devices only!
    # await harness.get_device_qualifier(
    #     length=0x0A, response=model.deviceQualifierDescriptor.get()[:10])

    await harness.get_device_descriptor(
        length=0x12, response=model.deviceDescriptor.get()[:0x12])
    await harness.get_configuration_descriptor(
        length=0x09, response=model.configDescriptor[1].get()[:9])

    # Read whole Configuration Descriptor
    total_length = model.configDescriptor[1].wTotalLength
    await harness.get_configuration_descriptor(
        total_length, response=model.configDescriptor[1].get())
    # NOTE Why exactly 265 bytes are requested below?
    await harness.get_configuration_descriptor(
        length=0x0109, response=model.configDescriptor[1].get())

    await harness.set_configuration(1)

    # *** Start of class-specific config ***
