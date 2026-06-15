"""Bulk loopback test for the usb_cdc core.

The usb_cdc cocotb wrapper (wrappers/generate_usb_cdc.py) wires the device's
bulk OUT FIFO straight back into its bulk IN FIFO, so every byte written to the
bulk OUT endpoint (EP1 OUT, 0x01) is echoed back on the bulk IN endpoint
(EP1 IN, 0x81).

This test enumerates the device and then exercises that data path: it sends a
full-size packet OUT and reads the identical bytes back IN, repeating with the
opposite data toggle to verify DATA0/DATA1 sequencing across packets. The
existing usb_cdc tests only cover control/enumeration/SOF traffic, so this is
the first test that validates the bulk data path.
"""
import cocotb
from cocotb.utils import get_sim_time

from cocotb_usb.harness import get_harness
from cocotb_usb.device import UsbDevice
from cocotb_usb.usb.pid import PID

from os import environ

descriptorFile = environ['TARGET_CONFIG']

DEVICE_ADDRESS = 20
# Bulk endpoint wire number (descriptors: OUT 0x01 / IN 0x81 -> endpoint 1).
BULK_EP = 1

model = UsbDevice(descriptorFile)


async def enumerate(harness):
    """Bring the device to the Configured state (mirrors test-enum)."""
    harness.max_packet_size = model.deviceDescriptor.bMaxPacketSize0
    await harness.reset()
    await harness.wait(1e3, units="us")

    await harness.port_reset(10e3)
    await harness.connect()
    await harness.wait(1e3, units="us")
    # After waiting (bus inactivity) let's start with SOF
    await harness.host_send_sof(0x01)
    await harness.get_device_descriptor(response=model.deviceDescriptor.get())

    await harness.set_device_address(DEVICE_ADDRESS)
    # There is a longish recovery period after setting address, so let's send
    # a SOF to make sure DUT doesn't suspend
    await harness.host_send_sof(0x02)
    await harness.get_configuration_descriptor(
        length=9,
        response=model.configDescriptor[1].get()[:9])

    total_config_len = model.configDescriptor[1].wTotalLength
    await harness.get_configuration_descriptor(
        length=total_config_len,
        response=model.configDescriptor[1].get()[:total_config_len])

    await harness.set_configuration(1)
    # Device should now be in "Configured" state


async def bulk_out(harness, data, datax):
    """Send a bulk OUT packet and expect the device to ACK it."""
    harness.packet_deadline = get_sim_time("us") + harness.MAX_DATA_PACKET_TIME
    xmit = cocotb.start_soon(
        harness.host_send(datax, DEVICE_ADDRESS, BULK_EP, data, PID.ACK))
    await xmit


async def bulk_in(harness, data, datax):
    """Read a bulk IN packet and assert it matches the expected bytes."""
    harness.packet_deadline = get_sim_time("us") + harness.MAX_DATA_PACKET_TIME
    recv = cocotb.start_soon(
        harness.host_recv(datax, DEVICE_ADDRESS, BULK_EP, data))
    await recv


@cocotb.test()
async def test_bulk_loopback(dut):
    harness = get_harness(dut)
    await enumerate(harness)

    # Use full-size (8-byte) packets so the device's IN FIFO emits a complete
    # max-packet and the round-trip is deterministic.
    dut._log.info("[Bulk loopback: first packet, DATA0]")
    payload0 = [0xde, 0xad, 0xbe, 0xef, 0x00, 0x11, 0x22, 0x33]
    await bulk_out(harness, payload0, PID.DATA0)
    await bulk_in(harness, payload0, PID.DATA0)

    # Second round verifies the data toggle advances on both directions.
    dut._log.info("[Bulk loopback: second packet, DATA1 toggle]")
    payload1 = [0x01, 0x23, 0x45, 0x67, 0x89, 0xab, 0xcd, 0xef]
    await bulk_out(harness, payload1, PID.DATA1)
    await bulk_in(harness, payload1, PID.DATA1)

    dut._log.info("[Bulk loopback OK]")
