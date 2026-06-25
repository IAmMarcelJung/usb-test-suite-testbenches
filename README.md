# usb-test-suite-testbenches

This repository contains test and wrapper scripts for USB IP cores, implemented using [cocotb](https://github.com/cocotb/cocotb) and [cocotb_usb](https://github.com/antmicro/usb-test-suite-cocotb-usb).

> [!NOTE]
>[Claude](https://www.anthropic.com/claude) was used to convert the setup to a Nix-based one and to add tests for USB CDC.

## Setup

You should use the [parent repository](https://github.com/antmicro/usb-test-suite-build) and follow the steps there to ensure the correct folder structure is maintained. Dependencies are managed via Nix.

## Usage

Execution is controlled by Makefile. To execute tests with default values, use:

```
make sim
```

Test output is saved to a `results.xml` file. Signal states are stored in `dump.vcd`.

If you want to switch targets, make sure to run `make clean`.

Basic options that can be set:
* `TEST_SCRIPT` - name of script from the *tests* directory to be executed, without the `.py` extension. Default is `test-enum`.
* `TARGET` - IP core to be tested. Supported values:
  * `valentyusb` (default)
  * `foboot`
  * `usb1device`
  * `tntusb`
  * `tinyfpgabl`
  * `usb_cdc`
* `TARGET_OPTIONS` - in case some are available in the wrapper script.

Other makefile targets:
* `decode` - decode USB transactions from the simulation. Produces `usb.pcap` for protocol-level analysis in Wireshark (packets, requests, enumeration). Uses `sigrok-cli` internally to decode the raw D+/D- signals from `usb.vcd`.

For example to run the Windows 10 enumeration test on Foboot core, use:

```
make TARGET=foboot TEST_SCRIPT=test-w10enum sim
```

The available test scripts live in the *tests* directory. USB CDC support adds:
* `test-cdc` and `test-cdc-loopback` - for the `usb_cdc` target.
* `test-valenty-cdc` - CDC test for the `valentyusb` target.

For example, to run the CDC loopback test on the usb_cdc core, use:

```
make TARGET=usb_cdc TEST_SCRIPT=test-cdc-loopback sim
```

## Debugging

To view the waveforms, you can use either [Surfer](https://surfer-project.org/):
```
surfer dump.vcd
```

or [GTKWave](http://gtkwave.sourceforge.net/):

```
gtkwave dump.vcd
```
Both are provided in the Nix environment.

For protocol decoding, run the `decode` target, then open the result in Wireshark:
```
make decode
wireshark usb.pcap
```
`sigrok-cli` (also provided by the Nix environment) decodes the raw D+/D- signals into `usb.pcap`.
