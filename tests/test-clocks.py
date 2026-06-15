from os import environ

import cocotb
from cocotb.clock import Clock

from cocotb_usb.harness import get_harness
from cocotb_usb.device import UsbDevice
from cocotb_usb.clocks import UnstableClock

DESCRIPTOR_FILE = environ['TARGET_CONFIG']

model = UsbDevice(DESCRIPTOR_FILE)


@cocotb.test()
async def test_accurate(dut):
    device_clock = Clock(dut.clk48_device, 20830, 'ps')
    cocotb.start_soon(device_clock.start())

    harness = get_harness(dut, decouple_clocks=True)
    harness.max_packet_size = model.deviceDescriptor.bMaxPacketSize0

    await harness.reset()
    await harness.connect()

    await harness.wait(1e3, units="us")

    await harness.port_reset(10e3)
    await harness.connect()
    await harness.wait(1e3, units="us")
    # After waiting (bus inactivity) let's start with SOF
    await harness.host_send_sof(0x01)

    await harness.get_device_descriptor(model.deviceDescriptor.get())


@cocotb.test()
async def test_drift(dut):
    device_clock = Clock(dut.clk48_device, 20830 + 6, 'ps')
    cocotb.start_soon(device_clock.start())

    harness = get_harness(dut, decouple_clocks=True)
    harness.max_packet_size = model.deviceDescriptor.bMaxPacketSize0

    await harness.reset()
    await harness.connect()

    await harness.wait(1e3, units="us")

    await harness.port_reset(10e3)
    await harness.connect()
    await harness.wait(1e3, units="us")
    # After waiting (bus inactivity) let's start with SOF
    await harness.host_send_sof(0x01)

    await harness.get_device_descriptor(model.deviceDescriptor.get())


@cocotb.test()
async def test_jitter(dut):
    device_clock = UnstableClock(dut.clk48_device, 20830, 3500, 3500, 'ps')
    cocotb.start_soon(device_clock.start())

    harness = get_harness(dut, decouple_clocks=True)
    harness.max_packet_size = model.deviceDescriptor.bMaxPacketSize0

    await harness.reset()
    await harness.connect()

    await harness.wait(1e3, units="us")
    await harness.port_reset(10e3)
    await harness.connect()
    await harness.wait(1e3, units="us")
    # After waiting (bus inactivity) let's start with SOF
    await harness.host_send_sof(0x01)

    await harness.get_device_descriptor(model.deviceDescriptor.get())
