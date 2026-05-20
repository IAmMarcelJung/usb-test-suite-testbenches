# BSD 3-Clause License
#
# Copyright (c) 2018, Luke Valenty
# Copyright (c) 2019 - 2021, Antmicro <www.antmicro.com>
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# * Redistributions of source code must retain the above copyright notice, this
#   list of conditions and the following disclaimer.
#
# * Redistributions in binary form must reproduce the above copyright notice,
#   this list of conditions and the following disclaimer in the documentation
#   and/or other materials provided with the distribution.
#
# * Neither the name of the copyright holder nor the names of its
#   contributors may be used to endorse or promote products derived from
#   this software without specific prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
# DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
# FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
# DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
# SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
# OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
# OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

# Tests for the Fomu Tri-Endpoint
import cocotb
from cocotb.triggers import RisingEdge

from cocotb_usb.harness import get_harness
from cocotb_usb.utils import grouper_tofit
from cocotb_usb.usb.endpoint import EndpointType, EndpointResponse
from cocotb_usb.usb.pid import PID


@cocotb.test()
async def iobuf_validate(dut):
    """Sanity test that the Wishbone bus actually works"""
    harness = get_harness(dut)
    await harness.reset()

    USB_PULLUP_OUT = harness.csrs['usb_pullup_out']
    val = await harness.read(USB_PULLUP_OUT)
    dut._log.info("Value at start: {}".format(val))
    if dut.usb_pullup != 0:
        raise AssertionError("USB pullup didn't start at zero")

    await harness.write(USB_PULLUP_OUT, 1)

    val = await harness.read(USB_PULLUP_OUT)
    dut._log.info("Memory value: {}".format(val))
    if val != 1:
        raise AssertionError("USB pullup is not set!")


@cocotb.test()
async def test_control_setup(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()
    # We write to address 0, because we just want to test that the control
    # circuitry works.  Normally you wouldn't do this.
    await harness.write(harness.csrs['usb_address'], 0)
    await harness.transaction_setup(
        0, [0x80, 0x06, 0x00, 0x06, 0x00, 0x00, 0x00, 0x00])
    await harness.transaction_data_in(0, 0, [])


@cocotb.test()
async def test_control_transfer_in_lazy(dut):
    """Test that we can transfer data in without immediately draining it"""
    epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
    epaddr_in = EndpointType.epaddr(0, EndpointType.IN)

    harness = get_harness(dut)
    await harness.reset()

    await harness.connect()
    await harness.write(harness.csrs['usb_address'], 0)
    # SETUP packet
    harness.dut._log.info("sending initial SETUP packet")
    # Send a SETUP packet without draining it on the device side
    await harness.host_send_token_packet(PID.SETUP, 0, epaddr_in)
    await harness.host_send_data_packet(
        PID.DATA0, [0x80, 0x06, 0x00, 0x06, 0x00, 0x00, 0x0A, 0x00])
    await harness.host_expect_ack()

    # Set it up so we ACK the final IN packet
    data = [
        0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B
    ]
    for b in data:
        await harness.write(harness.csrs['usb_in_data'], b)

    # Send a few packets while we "process" the data as a slow host
    for i in range(2):
        await harness.host_send_token_packet(PID.IN, 0, 0)
        dut._log.info("Expecting NAK during processing...")
        await harness.host_expect_nak()

    # Queue the IN response packet
    await harness.write(harness.csrs['usb_in_ctrl'], 0)

    # Read the data
    setup_data = await harness.drain_setup()
    if len(setup_data) != 10:
        raise AssertionError(
            "1. expected setup data to be 10 bytes, but was {} bytes: {}".
            format(len(setup_data), setup_data))

    # Perform the final "read"
    await harness.host_recv(PID.DATA1, 0, 0, data)

    # Status stage
    await harness.set_response(epaddr_out, EndpointResponse.ACK)
    await harness.transaction_status_out(0, epaddr_out)

    # SET ADDRESS
    harness.dut._log.info("setting USB address")
    # Set the address.  Again, don't drain the device side yet.
    await harness.host_send_token_packet(PID.SETUP, 0, epaddr_out)
    await harness.host_send_data_packet(PID.DATA0, [0x00, 0x05, 11, 0x00,
                                                    0x00, 0x00, 0x00, 0x00])
    await harness.host_expect_ack()

    # Send a few packets while we "process" the data as a slow host
    for i in range(2):
        await harness.host_send_token_packet(PID.IN, 0, 0)
        await harness.host_expect_nak()

    setup_data = await harness.drain_setup()
    if len(setup_data) != 10:
        raise AssertionError(
            "2. expected setup data to be 10 bytes, but was {} bytes: {}".
            format(len(setup_data), data))
    # Note: the `out` buffer hasn't been drained yet

    await harness.set_response(epaddr_in, EndpointResponse.ACK)
    await harness.host_send_token_packet(PID.IN, 0, 0)
    await harness.host_expect_data_packet(PID.DATA1, [])
    await harness.host_send_ack()

    for i in range(1532, 1541):
        await harness.host_send_sof(i)

    # STALL TEST
    harness.dut._log.info("sending a STALL test")
    # Send a SETUP packet without draining it on the device side
    await harness.host_send_token_packet(PID.SETUP, 0, epaddr_in)
    await harness.host_send_data_packet(PID.DATA0, [0x80, 0x06, 0x00, 0x06,
                                                    0x00, 0x00, 0x0A, 0x00])
    await harness.host_expect_ack()

    # Send a few packets while we "process" the data as a slow host
    for i in range(2):
        await harness.host_send_token_packet(PID.IN, 0, 0)
        await harness.host_expect_nak()

    # Read the data, which should unblock the sending
    setup_data = await harness.drain_setup()
    if len(setup_data) != 10:
        raise AssertionError("1. expected setup data to be 10 bytes, "
<<<<<<< Updated upstream
                          "but was {} bytes: {}".format(len(setup_data),
                                                        setup_data))
=======
                             "but was {} bytes: {}".format(len(setup_data),
                                                           setup_data))
>>>>>>> Stashed changes
    await harness.write(harness.csrs['usb_in_ctrl'], 0x40)  # Set STALL

    # Perform the final "read"
    await harness.host_send_token_packet(PID.IN, 0, 0)
    await harness.host_expect_stall()

    # RESUMING
    # Send a SETUP packet to the wrong endpoint
    harness.dut._log.info("sending a packet to the wrong endpoint "
                          "that should be ignored")
    await harness.host_send_token_packet(PID.SETUP, 11, epaddr_in)
    await harness.host_send_data_packet(
        PID.DATA0, [0x80, 0x06, 0x00, 0x06, 0x00, 0x00, 0x0A, 0x00])
    # await harness.host_expect_ack()

    await harness.write(harness.csrs['usb_address'], 11)

    # SETUP packet without draining
    harness.dut._log.info("sending a packet without draining SETUP")
    # Send a SETUP packet without draining it on the device side
    await harness.host_send_token_packet(PID.SETUP, 11, epaddr_in)
    await harness.host_send_data_packet(
        PID.DATA0, [0x80, 0x06, 0x00, 0x06, 0x00, 0x00, 0x0A, 0x00])
    await harness.host_expect_ack()

    # Set it up so we ACK the final IN packet
    data = [
        0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A, 0x0B
    ]
    for b in data:
        await harness.write(harness.csrs['usb_in_data'], b)

    # Send a few packets while we "process" the data as a slow host
    for i in range(2):
        await harness.host_send_token_packet(PID.IN, 11, 0)
        await harness.host_expect_nak()

    # Read the data and queue the IN packet, which should unblock the sending
    harness.dut._log.info("draining SETUP which should unblock it")
    setup_data = await harness.drain_setup()
    if len(setup_data) != 10:
        raise AssertionError(
            "3. expected setup data to be 10 bytes, but was {} bytes: {}".
            format(len(setup_data), setup_data))
    await harness.write(harness.csrs['usb_in_ctrl'], 0)

    # Perform the final send
    await harness.host_send_token_packet(PID.IN, 11, 0)
    await harness.host_expect_data_packet(PID.DATA1, data)
    await harness.host_send_ack()


@cocotb.test()
async def test_control_transfer_in_large(dut):
    """Test that we can transfer data in without immediately draining it"""
    epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
    epaddr_in = EndpointType.epaddr(0, EndpointType.IN)

    harness = get_harness(dut)
    await harness.reset()

    await harness.connect()
    await harness.write(harness.csrs['usb_address'], 0)

    # Set address to 11
    await harness.control_transfer_out(
        0,
        # Set address (to 11)
        [0x00, 0x05, 11, 0x00, 0x00, 0x00, 0x00, 0x00],
        # 18 byte descriptor, max packet size 8 bytes
        None,
    )
    await harness.write(harness.csrs['usb_address'], 11)

    # Send a packet that's longer than 64 bytes
    string_data = [
        0x4e, 0x3, 0x46, 0x0, 0x6f, 0x0, 0x6d, 0x0,
        0x75, 0x0, 0x20, 0x0, 0x44, 0x0, 0x46, 0x0,
        0x55, 0x0, 0x20, 0x0, 0x42, 0x0, 0x6f, 0x0,
        0x6f, 0x0, 0x74, 0x0, 0x6c, 0x0, 0x6f, 0x0,
        0x61, 0x0, 0x64, 0x0, 0x65, 0x0, 0x72, 0x0,
        0x20, 0x0, 0x76, 0x0, 0x31, 0x0, 0x2e, 0x0,
        0x38, 0x0, 0x2e, 0x0, 0x37, 0x0, 0x2d, 0x0,
        0x38, 0x0, 0x2d, 0x0, 0x67, 0x0, 0x31, 0x0,
        0x36, 0x0, 0x36, 0x0, 0x34, 0x0, 0x66, 0x0,
        0x33, 0x0, 0x35, 0x0, 0x0, 0x0
    ]

    # Send a SETUP packet without draining it on the device side
    await harness.host_send_token_packet(PID.SETUP, 11, epaddr_in)
    await harness.host_send_data_packet(
        PID.DATA0, [0x80, 0x06, 0x02, 0x03, 0x09, 0x04, 0xFF, 0x00])
    await harness.host_expect_ack()
    await harness.drain_setup()

    # Send a few packets while we "process" the data as a slow host
    for i in range(3):
        await harness.host_send_token_packet(PID.IN, 11, 0)
        await harness.host_expect_nak()

    datax = PID.DATA1
    sent_data = 0
    for i, chunk in enumerate(grouper_tofit(64, string_data)):
        sent_data = 1
        harness.dut._log.debug("Actual data we're expecting: {}".format(chunk))
        for b in chunk:
            await harness.write(harness.csrs['usb_in_data'], b)
        await harness.write(harness.csrs['usb_in_ctrl'], 0)
        recv = cocotb.start_soon(harness.host_recv(datax, 11, 0, chunk))
        await recv

        # Send a few packets while we "process" the data as a slow host
        for i in range(3):
            await harness.host_send_token_packet(PID.IN, 11, 0)
            await harness.host_expect_nak()

        if datax == PID.DATA0:
            datax = PID.DATA1
        else:
            datax = PID.DATA0
    if not sent_data:
        await harness.write(harness.csrs['usb_in_ctrl'], 0)
        recv = cocotb.start_soon(harness.host_recv(datax, 11, 0, []))
        await harness.send_data(datax, 0, string_data)
        await recv

    await harness.set_response(epaddr_out, EndpointResponse.ACK)
    await harness.host_send_token_packet(PID.OUT, 11, 0)
    await harness.host_send_data_packet(PID.DATA0, [])
    await harness.host_expect_ack()


@cocotb.test()
async def test_sof_stuffing(dut):
    harness = get_harness(dut)
    await harness.reset()

    await harness.connect()
    await harness.host_send_sof(0x04ff)
    await harness.host_send_sof(0x0512)
    await harness.host_send_sof(0x06e1)
    await harness.host_send_sof(0x0519)


@cocotb.test()
async def test_sof_is_ignored(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    addr = 0x20
    epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
    await harness.write(harness.csrs['usb_address'], addr)

    data = [0, 1, 8, 0, 4, 3, 0, 0]

    async def send_setup_and_sof():
        # Send SOF packet
        await harness.host_send_sof(2)

        # Setup stage
        # ------------------------------------------
        # Send SETUP packet
        await harness.host_send_token_packet(PID.SETUP, addr,
                                             EndpointType.epnum(epaddr_out))

        # Send another SOF packet
        await harness.host_send_sof(3)

        # Data stage
        # ------------------------------------------
        # Send DATA packet
        await harness.host_send_data_packet(PID.DATA1, data)
        await harness.host_expect_ack()

        # Send another SOF packet
        await harness.host_send_sof(4)

    # Indicate that we're ready to receive data to EP0
    # harness.write(harness.csrs['usb_in_ctrl'], 0)

    xmit = cocotb.start_soon(send_setup_and_sof())
    await harness.expect_setup(epaddr_out, data)
    await xmit

    # # Status stage
    # # ------------------------------------------
    await harness.set_response(epaddr_out, EndpointResponse.ACK)
    await harness.transaction_status_out(addr, epaddr_out)


@cocotb.test()
async def test_control_setup_clears_stall(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    addr = 28
    epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
    await harness.write(harness.csrs['usb_address'], addr)
    await harness.host_send_sof(0)

    d = [0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0, 0]
    setup_data = [0x80, 0x06, 0x00, 0x03, 0x00, 0x00, 0x00, 0x00]

    # Send the data -- just to ensure that things are working
    harness.dut._log.info("sending data to confirm things are working")
    await harness.transaction_data_out(addr, epaddr_out, d)

    # Send it again to ensure we can re-queue things.
    harness.dut._log.info("sending data to confirm we can re-queue")
    await harness.transaction_data_out(addr, epaddr_out, d)

    # STALL the endpoint now
    harness.dut._log.info("stalling EP0 IN")
    await harness.write(harness.csrs['usb_in_ctrl'], 0x40)

    # Do another receive, which should fail
    harness.dut._log.info("next transaction should stall")
    await harness.host_send_token_packet(PID.IN, addr, 0)
    await harness.host_expect_stall()

    # Do a SETUP, which should pass
    harness.dut._log.info("doing a SETUP on EP0, which should clear the stall")
    await harness.control_transfer_in(addr, setup_data)

    # Finally, do one last transfer, which should succeed now
    # that the endpoint is unstalled.
    harness.dut._log.info("doing an IN transfer to make sure it's cleared")
    await harness.transaction_data_in(addr, epaddr_out, d, datax=PID.DATA1)


@cocotb.test()
async def test_control_transfer_in_nak_data(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    addr = 0
    await harness.write(harness.csrs['usb_address'], addr)
    # Get descriptor, Index 0, Type 03, LangId 0000, wLength 64
    setup_data = [0x80, 0x06, 0x00, 0x03, 0x00, 0x00, 0x40, 0x00]
    in_data = [0x04, 0x03, 0x09, 0x04]

    epaddr_in = EndpointType.epaddr(0, EndpointType.IN)
    # await harness.clear_pending(epaddr_in)

    await harness.write(harness.csrs['usb_address'], addr)

    # Setup stage
    # -----------
    await harness.transaction_setup(addr, setup_data)

    # Data stage
    # -----------
    await harness.set_response(epaddr_in, EndpointResponse.NAK)
    await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
    await harness.host_expect_nak()

    await harness.set_data(epaddr_in, in_data)
    await harness.set_response(epaddr_in, EndpointResponse.ACK)
    await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
    await harness.host_expect_data_packet(PID.DATA1, in_data)
    await harness.host_send_ack()
<<<<<<< Updated upstream


# @cocotb.test()
# def test_control_transfer_in_nak_status(dut):
#     harness = get_harness(dut)
#     await harness.reset()
#     await harness.connect()

#     addr = 20
#     setup_data = [0x00, 0x06, 0x00, 0x06, 0x00, 0x00, 0x0A, 0x00]
#     out_data = [0x00, 0x01]

#     epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
#     epaddr_in = EndpointType.epaddr(0, EndpointType.IN)
#     await harness.clear_pending(epaddr_out)
#     await harness.clear_pending(epaddr_in)

#     # Setup stage
#     # -----------
#     await harness.transaction_setup(addr, setup_data)

#     # Data stage
#     # ----------
#     await harness.set_response(epaddr_out, EndpointResponse.ACK)
#     await harness.transaction_data_out(addr, epaddr_out, out_data)

#     # Status stage
#     # ----------
#     await harness.set_response(epaddr_in, EndpointResponse.NAK)

#     await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
#     await harness.host_expect_nak()

#     await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
#     await harness.host_expect_nak()

#     await harness.set_response(epaddr_in, EndpointResponse.ACK)
#     await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
#     await harness.host_expect_data_packet(PID.DATA1, [])
#     await harness.host_send_ack()
#     await harness.clear_pending(epaddr_in)
=======
>>>>>>> Stashed changes


@cocotb.test()
async def test_control_transfer_in(dut):
    """Low-level test for register states during IN transfer"""
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.OUT))
    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.IN))
    epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
    epaddr_in = EndpointType.epaddr(0, EndpointType.IN)
    ADDR = 20
    SETUP_DATA = [0x80, 0x06, 0x00, 0x06, 0x00, 0x00, 0x0A, 0x00]
    DESCRIPTOR_DATA = [
            0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A,
            0x0B
        ]
    await harness.write(harness.csrs['usb_address'], 20)
    await harness.host_send_sof(0)

    setup_ev = await harness.read(harness.csrs['usb_setup_ev_pending'])
    if setup_ev != 0:
        raise AssertionError("setup_ev should be 0 at the start of the test, "
<<<<<<< Updated upstream
                          "was: {:02x}".format(setup_ev))
=======
                             "was: {:02x}".format(setup_ev))
>>>>>>> Stashed changes

    # Setup stage
    harness.dut._log.info("setup stage")
    await harness.transaction_setup(ADDR, SETUP_DATA)

    # Data stage
    in_ev = await harness.read(harness.csrs['usb_in_ev_pending'])
    if in_ev != 0:
        raise AssertionError("in_ev should be 0 at the start of the test, "
<<<<<<< Updated upstream
                          "was: {:02x}".format(in_ev))
=======
                             "was: {:02x}".format(in_ev))
>>>>>>> Stashed changes
    harness.dut._log.info("data stage")
    await harness.transaction_data_in(ADDR, epaddr_in, DESCRIPTOR_DATA)

    # Give the signal two clock cycles to percolate through the event manager
    await RisingEdge(harness.dut.clk12)
    await RisingEdge(harness.dut.clk12)

    # Status stage
    await harness.write(harness.csrs['usb_out_ctrl'], 0x10)  # Empty IN packet
    harness.dut._log.info("status stage")
    out_ev = await harness.read(harness.csrs['usb_out_ev_pending'])
    if out_ev != 0:
        raise AssertionError("i: out_ev should be 0 at the start of the test, "
<<<<<<< Updated upstream
                          "was: {:02x}".format(out_ev))
=======
                             "was: {:02x}".format(out_ev))
>>>>>>> Stashed changes
    await harness.transaction_status_out(ADDR, epaddr_out)
    await RisingEdge(harness.dut.clk12)

    # give two cycles to percolate through multiregs and event manager
    await RisingEdge(harness.dut.clk12)
    await RisingEdge(harness.dut.clk12)

    out_ev = await harness.read(harness.csrs['usb_out_ev_pending'])
    if out_ev != 1:
        raise AssertionError("i: out_ev should be 1 at the end of the test, "
<<<<<<< Updated upstream
                          "was: {:02x}".format(out_ev))
=======
                             "was: {:02x}".format(out_ev))
>>>>>>> Stashed changes
    await harness.write(harness.csrs['usb_out_ctrl'], 0x20)  # Reset FIFO
    await harness.write(harness.csrs['usb_out_ev_pending'], out_ev)


@cocotb.test()
async def test_control_transfer_out(dut):
    """Low-level test for register states during OUT transfer"""
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.OUT))
    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.IN))
    epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
    epaddr_in = EndpointType.epaddr(0, EndpointType.IN)
    ADDR = 20
    SETUP_DATA = [0x00, 0x06, 0x00, 0x06, 0x00, 0x00, 0x0A, 0x00]
    DESCRIPTOR_DATA = [
            0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x0A,
            0x0B
        ]
    await harness.write(harness.csrs['usb_address'], ADDR)
    await harness.host_send_sof(0)

    if (SETUP_DATA[0] & 0x80) == 0x80:
        raise Exception("setup_data indicated an IN transfer, but you "
                        "requested an OUT transfer")

    setup_ev = await harness.read(harness.csrs['usb_setup_ev_pending'])
    if setup_ev != 0:
        raise AssertionError("setup_ev should be 0 at the start of the test, "
<<<<<<< Updated upstream
                          "was: {:02x}".format(setup_ev))
=======
                             "was: {:02x}".format(setup_ev))
>>>>>>> Stashed changes

    # Setup stage
    harness.dut._log.info("setup stage")
    await harness.transaction_setup(ADDR, SETUP_DATA)

    # Data stage
    out_ev = await harness.read(harness.csrs['usb_out_ev_pending'])
    if out_ev != 0:
        raise AssertionError("out_ev should be 0 at the start of the test, "
<<<<<<< Updated upstream
                          "was: {:02x}".format(out_ev))
=======
                             "was: {:02x}".format(out_ev))
>>>>>>> Stashed changes
    harness.dut._log.info("data stage")
    await harness.transaction_data_out(ADDR, epaddr_out, DESCRIPTOR_DATA)

    # Status stage
    harness.dut._log.info("status stage")
    await harness.write(harness.csrs['usb_in_ctrl'], 0)  # Send empty IN packet
    in_ev = await harness.read(harness.csrs['usb_in_ev_pending'])
    if in_ev != 0:
        raise AssertionError("o: in_ev should be 0 at the start of the test, "
<<<<<<< Updated upstream
                          "was: {:02x}".format(in_ev))
=======
                             "was: {:02x}".format(in_ev))
>>>>>>> Stashed changes
    await harness.transaction_status_in(ADDR, epaddr_in)
    await RisingEdge(harness.dut.clk12)
    await RisingEdge(harness.dut.clk12)
    await harness.write(harness.csrs['usb_in_ctrl'], 1 << 5)  # Reset IN buffer
    await RisingEdge(harness.dut.clk12)
    await RisingEdge(harness.dut.clk12)


@cocotb.test()
async def test_control_transfer_in_out(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.OUT))
    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.IN))

    await harness.control_transfer_in(
        0,
        # Get device descriptor
        [0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 00],
        # 18 byte descriptor, max packet size 8 bytes
        [
            0x12, 0x01, 0x10, 0x02, 0x02, 0x00, 0x00, 0x40, 0x09, 0x12, 0xB1,
            0x70, 0x01, 0x01, 0x01, 0x02, 00, 0x01
        ],
    )

    await harness.control_transfer_out(
        0,
        # Set address (to 11)
        [0x00, 0x05, 0x0B, 0x00, 0x00, 0x00, 0x00, 0x00],
        # 18 byte descriptor, max packet size 8 bytes
        None,
    )


@cocotb.test()
async def test_control_transfer_in_out_in(dut):
    """This transaction is pretty much the first thing any OS will do"""
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.OUT))
    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.IN))
    await harness.write(harness.csrs['usb_address'], 0)

    await harness.control_transfer_in(
        0,
        # Get device descriptor
        [0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 00],
        # 18 byte descriptor, max packet size 8 bytes
        [
            0x12, 0x01, 0x10, 0x02, 0x02, 0x00, 0x00, 0x40, 0x09, 0x12, 0xB1,
            0x70, 0x01, 0x01, 0x01, 0x02, 00, 0x01
        ],
    )

    await harness.control_transfer_out(
        0,
        # Set address (to 11)
        [0x00, 0x05, 11, 0x00, 0x00, 0x00, 0x00, 0x00],
        # 18 byte descriptor, max packet size 8 bytes
        None,
    )

    await harness.write(harness.csrs['usb_address'], 11)

    await harness.control_transfer_in(
        11,
        # Get device descriptor
        [0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 00],
        # 18 byte descriptor, max packet size 8 bytes
        [
            0x12, 0x01, 0x10, 0x02, 0x02, 0x00, 0x00, 0x40, 0x09, 0x12, 0xB1,
            0x70, 0x01, 0x01, 0x01, 0x02, 00, 0x01
        ],
    )


@cocotb.test()
async def test_control_transfer_out_in(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.OUT))
    await harness.clear_pending(EndpointType.epaddr(0, EndpointType.IN))
    await harness.write(harness.csrs['usb_address'], 0)

    await harness.control_transfer_out(
        0,
        # Set address (to 20)
        [0x00, 0x05, 20, 0x00, 0x00, 0x00, 0x00, 0x00],
        # 18 byte descriptor, max packet size 8 bytes
        None,
    )

    await harness.write(harness.csrs['usb_address'], 20)

    await harness.control_transfer_in(
        20,
        # Get device descriptor
        [0x80, 0x06, 0x00, 0x01, 0x00, 0x00, 0x40, 00],
        # 18 byte descriptor, max packet size 8 bytes
        [
            0x12, 0x01, 0x10, 0x02, 0x02, 0x00, 0x00, 0x40, 0x09, 0x12, 0xB1,
            0x70, 0x01, 0x01, 0x01, 0x02, 00, 0x01
        ],
    )


<<<<<<< Updated upstream
# @cocotb.test()
# def test_control_transfer_out_nak_data(dut):
#     harness = get_harness(dut)
#     await harness.reset()
#     await harness.connect()

#     addr = 20
#     setup_data = [0x80, 0x06, 0x00, 0x06, 0x00, 0x00, 0x0A, 0x00]
#     out_data = [
#         0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
#         0x08, 0x09, 0x0A, 0x0B,
#     ]

#     epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)
#     await harness.clear_pending(epaddr_out)

#     # Setup stage
#     # -----------
#     await harness.transaction_setup(addr, setup_data)

#     # Data stage
#     # ----------
#     await harness.set_response(epaddr_out, EndpointResponse.NAK)
#     await harness.host_send_token_packet(PID.OUT, addr, epaddr_out)
#     await harness.host_send_data_packet(PID.DATA1, out_data)
#     await harness.host_expect_nak()

#     await harness.host_send_token_packet(PID.OUT, addr, epaddr_out)
#     await harness.host_send_data_packet(PID.DATA1, out_data)
#     await harness.host_expect_nak()

#     #for i in range(200):
#     #    yield

#     await harness.set_response(epaddr_out, EndpointResponse.ACK)
#     await harness.host_send_token_packet(PID.OUT, addr, epaddr_out)
#     await harness.host_send_data_packet(PID.DATA1, out_data)
#     await harness.host_expect_ack()
#     await harness.host_expect_data(epaddr_out, out_data)
#     await harness.clear_pending(epaddr_out)


=======
>>>>>>> Stashed changes
@cocotb.test()
async def test_in_transfer(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    addr = 0
    epaddr = EndpointType.epaddr(1, EndpointType.IN)
    await harness.write(harness.csrs['usb_address'], addr)

    d = [0x1, 0x2, 0x3, 0x4, 0x5, 0x6, 0x7, 0x8]

    await harness.clear_pending(epaddr)
    await RisingEdge(harness.dut.clk12)
    await RisingEdge(harness.dut.clk12)
    await harness.set_response(epaddr, EndpointResponse.NAK)

    await harness.set_data(epaddr, d[:4])
    await harness.set_response(epaddr, EndpointResponse.ACK)
    await harness.host_send_token_packet(PID.IN, addr,
                                         EndpointType.epnum(epaddr))
    await harness.host_expect_data_packet(PID.DATA0, d[:4])
    await harness.host_send_ack()

    pending = await harness.pending(epaddr)
    if pending:
        raise AssertionError("data was still pending")

    # need to wait 3 clk12 cycles after packet received for
    # rx packet machine to reset
    await RisingEdge(harness.dut.clk12)
    await RisingEdge(harness.dut.clk12)
    await RisingEdge(harness.dut.clk12)

    await harness.set_data(epaddr, d[4:])
    await harness.set_response(epaddr, EndpointResponse.ACK)

    await harness.host_send_token_packet(PID.IN, addr,
                                         EndpointType.epnum(epaddr))
    await harness.host_expect_data_packet(PID.DATA1, d[4:])
    await harness.host_send_ack()


@cocotb.test()
async def test_in_transfer_stuff_last(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    addr = 28
    epaddr = EndpointType.epaddr(1, EndpointType.IN)
    await harness.write(harness.csrs['usb_address'], addr)

    d = [0x37, 0x75, 0x00, 0xe0]

    await harness.clear_pending(epaddr)
    await harness.set_response(epaddr, EndpointResponse.NAK)

    await harness.set_data(epaddr, d)
    await harness.set_response(epaddr, EndpointResponse.ACK)
    await harness.host_send_token_packet(PID.IN, addr, epaddr)
    await harness.host_expect_data_packet(PID.DATA0, d)


@cocotb.test()
async def test_debug_in(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    addr = 0
    await harness.write(harness.csrs['usb_address'], addr)
    # The "scratch" register defaults to 0x12345678 at boot.
    reg_addr = harness.csrs['ctrl_scratch']
    setup_data = [
        0xc3, 0x00, (reg_addr >> 0) & 0xff, (reg_addr >> 8) & 0xff,
        (reg_addr >> 16) & 0xff, (reg_addr >> 24) & 0xff, 0x04, 0x00
    ]
    epaddr_in = EndpointType.epaddr(0, EndpointType.IN)
    epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)

    await harness.transaction_data_in(addr,
                                      epaddr_in, [0x2, 0x4, 0x6, 0x8, 0xa],
                                      chunk_size=64)

    await harness.clear_pending(epaddr_out)
    await harness.clear_pending(epaddr_in)

    # Setup stage
    await harness.host_send_token_packet(PID.SETUP, addr, epaddr_out)
    await harness.host_send_data_packet(PID.DATA0, setup_data)
    await harness.host_expect_ack()

    # Data stage
    await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
    await harness.host_expect_data_packet(PID.DATA1, [0x12, 0, 0, 0])
    await harness.host_send_ack()

    # Status stage
    await harness.host_send_token_packet(PID.OUT, addr, epaddr_in)
    await harness.host_send_data_packet(PID.DATA1, [])
    await harness.host_expect_ack()
<<<<<<< Updated upstream


# @cocotb.test()
# def test_debug_in_missing_ack(dut):
#     harness = get_harness(dut)
#     await harness.reset()
#     await harness.connect()

#     addr = 28
#     reg_addr = harness.csrs['ctrl_scratch']
#     setup_data = [0xc3, 0x00,
#                     (reg_addr >> 0) & 0xff,
#                     (reg_addr >> 8) & 0xff,
#                     (reg_addr >> 16) & 0xff,
#                     (reg_addr >> 24) & 0xff, 0x04, 0x00]
#     epaddr_in = EndpointType.epaddr(0, EndpointType.IN)
#     epaddr_out = EndpointType.epaddr(0, EndpointType.OUT)

#     # Setup stage
#     await harness.host_send_token_packet(PID.SETUP, addr, epaddr_out)
#     await harness.host_send_data_packet(PID.DATA0, setup_data)
#     await harness.host_expect_ack()

#     # Data stage (missing ACK)
#     await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
#     await harness.host_expect_data_packet(PID.DATA1, [0x12, 0, 0, 0])

#     # Data stage
#     await harness.host_send_token_packet(PID.IN, addr, epaddr_in)
#     await harness.host_expect_data_packet(PID.DATA1, [0x12, 0, 0, 0])
#     await harness.host_send_ack()

#     # Status stage
#     await harness.host_send_token_packet(PID.OUT, addr, epaddr_out)
#     await harness.host_send_data_packet(PID.DATA1, [])
#     await harness.host_expect_ack()
=======
>>>>>>> Stashed changes


@cocotb.test()
async def test_debug_out(dut):
    harness = get_harness(dut)
    await harness.reset()
    await harness.connect()

    addr = 0
    await harness.write(harness.csrs['usb_address'], addr)
    reg_addr = harness.csrs['ctrl_scratch']
    setup_data = [
        0x43, 0x00, (reg_addr >> 0) & 0xff, (reg_addr >> 8) & 0xff,
        (reg_addr >> 16) & 0xff, (reg_addr >> 24) & 0xff, 0x04, 0x00
    ]
    ep0in_addr = EndpointType.epaddr(0, EndpointType.IN)
    ep1in_addr = EndpointType.epaddr(1, EndpointType.IN)
    ep0out_addr = EndpointType.epaddr(0, EndpointType.OUT)

    # Force Wishbone to acknowledge the packet
    await harness.clear_pending(ep0out_addr)
    await harness.clear_pending(ep0in_addr)
    await harness.clear_pending(ep1in_addr)

    # Setup stage
    await harness.host_send_token_packet(PID.SETUP, addr, ep0out_addr)
    await harness.host_send_data_packet(PID.DATA0, setup_data)
    await harness.host_expect_ack()

    # Data stage
    await harness.host_send_token_packet(PID.OUT, addr, ep0out_addr)
    await harness.host_send_data_packet(PID.DATA1, [0x42, 0, 0, 0])
    await harness.host_expect_ack()

    # Status stage (wrong endopint)
    await harness.host_send_token_packet(PID.IN, addr, ep1in_addr)
    await harness.host_expect_nak()

    # Status stage
    await harness.host_send_token_packet(PID.IN, addr, ep0in_addr)
    await harness.host_expect_data_packet(PID.DATA1, [])
    await harness.host_send_ack()

    new_value = await harness.read(reg_addr)
    if new_value != 0x42:
        raise AssertionError(
            "memory at 0x{:08x} should be 0x{:08x}, but memory value\
            was 0x{:08x}".format(reg_addr, 0x42, new_value))
