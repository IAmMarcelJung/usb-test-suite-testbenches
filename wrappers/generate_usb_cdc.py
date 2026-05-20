#!/usr/bin/env python3
"""Generate dut.v for usb_cdc — pure Verilog, no LiteX needed."""

import argparse
import os

DUT_V = """\
`timescale 100ps / 1ps

// Wrapper adapting usb_cdc to the cocotb USB test harness interface.
//
// Port mapping:
//   clk_clk48   -> clk_i  (48 MHz with BIT_SAMPLES=4)
//   reset        -> ~rstn_i (active-high in; active-low in core)
//   usb_d_p/d_n -> inout tristate: driven by core when tx_en_o=1, else Z
//   usb_pullup  -> dp_pu_o
//   usb_tx_en   -> tx_en_o
//
// Data path: loopback (OUT FIFO -> IN FIFO) so bulk transfer tests work.

module dut (
    input  clk_clk48,
    input  reset,
    inout  usb_d_p,
    inout  usb_d_n,
    output usb_pullup,
    output usb_tx_en
);

wire dp_tx, dn_tx, tx_en;

// Drive bus when transmitting, release to host otherwise
assign usb_d_p   = tx_en ? dp_tx : 1'bz;
assign usb_d_n   = tx_en ? dn_tx : 1'bz;
assign usb_tx_en = tx_en;

wire [7:0] out_data;
wire       out_valid;
wire       in_ready;

// Loopback: echo received bytes back to the host
usb_cdc #(
    .VENDORID              (16'h1209),
    .PRODUCTID             (16'h5BF0),
    .IN_BULK_MAXPACKETSIZE (8),
    .OUT_BULK_MAXPACKETSIZE(8),
    .BIT_SAMPLES           (4),
    .USE_APP_CLK           (0)
) u_usb_cdc (
    .clk_i        (clk_clk48),
    .rstn_i       (~reset),
    .app_clk_i    (clk_clk48),
    // OUT (host->device) -> IN (device->host) loopback
    .out_data_o   (out_data),
    .out_valid_o  (out_valid),
    .out_ready_i  (in_ready),
    .in_data_i    (out_data),
    .in_valid_i   (out_valid),
    .in_ready_o   (in_ready),
    .frame_o      (),
    .configured_o (),
    // USB physical interface
    .dp_pu_o      (usb_pullup),
    .tx_en_o      (tx_en),
    .dp_tx_o      (dp_tx),
    .dn_tx_o      (dn_tx),
    .dp_rx_i      (usb_d_p),
    .dn_rx_i      (usb_d_n)
);

endmodule
"""


def main():
    parser = argparse.ArgumentParser(
        description="Generate dut.v for usb_cdc cocotb testbench")
    parser.add_argument("--dir", default="build",
                        help="Output directory (default: build)")
    args = parser.parse_args()

    out_dir = os.path.join(args.dir, "gateware")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "dut.v")
    with open(out_path, "w") as f:
        f.write(DUT_V)
    print(f"Written {out_path}")


if __name__ == "__main__":
    main()
