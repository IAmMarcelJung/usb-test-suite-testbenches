import cocotb

from cocotb_usb.harness import get_harness
from cocotb_usb.device import UsbDevice
from cocotb_usb.descriptors import Descriptor

from os import environ

descriptorFile = environ['TARGET_CONFIG']

DEVICE_ADDRESS = 5

model = UsbDevice(descriptorFile)


@cocotb.test()
async def test_macos_enumeration(dut):
    harness = get_harness(dut)
    harness.max_packet_size = model.deviceDescriptor.bMaxPacketSize0
    await harness.reset()
    await harness.wait(1e3, units="us")

    await harness.port_reset(20e3)  # 20 ms
    await harness.connect()
    await harness.wait(1e3, units="us")
    # After waiting (bus inactivity) let's start with SOF
    await harness.host_send_sof(0x01)
    await harness.set_device_address(DEVICE_ADDRESS)
    # There is a longish recovery period after setting address, so let's send
    # a SOF to make sure DUT doesn't suspend
    await harness.host_send_sof(0x02)
    await harness.get_device_descriptor(response=model.deviceDescriptor.get())

    # If a device implements string descriptors, it must support ENG LangId
    LANG_ID = Descriptor.LangId.ENG

    for idx in (model.deviceDescriptor.iProduct,
                model.deviceDescriptor.iManufacturer,
                model.deviceDescriptor.iSerialNumber):
        if idx != 0:
            # Get first two bytes (to get length?)
            await harness.get_string_descriptor(
                lang_id=LANG_ID,
                idx=idx,
                length=2,
                response=model.stringDescriptor[LANG_ID][idx].get()[:2])
            total_length = model.stringDescriptor[LANG_ID][idx].bLength
            # Read whole descriptor
            await harness.get_string_descriptor(
                lang_id=Descriptor.LangId.ENG,
                idx=idx,
                length=total_length,
                response=model.stringDescriptor[LANG_ID][idx].get())

    await harness.get_configuration_descriptor(
        length=9,
        # Device must implement at least one configuration
        response=model.configDescriptor[1].get()[:9])

    total_config_len = model.configDescriptor[1].wTotalLength
    await harness.get_configuration_descriptor(
        length=total_config_len,
        response=model.configDescriptor[1].get()[:total_config_len])

    await harness.set_configuration(1)
    # Device is in CONFIGURED state now

    # TODO: Class-specific config
