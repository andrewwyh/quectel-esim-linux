# Quectel eSIM for Linux

An experimental Python command-line tool for managing eSIM profiles on the Quectel RM520N-GL. It connects lpac to the modem through a virtual AT port and MBIM UICC pass-through.

## Hardware status

On a ThinkPad T14s Gen 6 running Ubuntu 26.04 with firmware `RM520NGLAAR03A03M4G_04.214.04.214`, the loader successfully opened the eSIM management channel, read an empty profile list, disabled pass-through and restored the original SIM slot.

**Carrier downloads and profile activation have only been tested with simulated responses.** Other modem models, port names and slot layouts are unverified. This tool assumes /dev/wwan0mbim0, MBIM slot 0 for the physical SIM and slot 1 for the eSIM.

## Requirements

- Python 3 and mbimcli (tested with libmbim 1.32.0)
- [lpac](https://github.com/estkme-group/lpac) at /usr/bin/lpac with AT and HTTPS support (tested with 2.3.0)
- Optional tools for diagnostics and alternative transports include qmicli, mmcli and fwupdmgr.

On Ubuntu, install the system dependencies and install lpac separately from a trusted source.

```sh
sudo apt install python3 libmbim-utils libqmi-utils modemmanager
./esim --help
python3 test_loader.py
```

Run tests from this directory without sudo. Tests use a real lpac process with simulated card responses and do not require modem access.

## List profiles

Use Wi-Fi because switching slots interrupts cellular service. Review the script before running it as root. Avoid running multiple modem management operations at once.

```sh
sudo ./esim diagnose
sudo ./esim --exclusive list
```

Check that slot 1 is the eSIM before proceeding. Type SWITCH if asked, then RESET to temporarily reset the card into pass-through mode. This is a SIM interface reset. The loader attempts to restore normal mode and the original slot on exit. Confirm the restoration messages.

## Install and enable

Proceed only after listing works. Use an activation string from your carrier. The prompt expects the complete LPA string and an optional confirmation code. Hidden input keeps the code out of shell history, but local process viewers may see codes in lpac arguments. Use a trusted machine. Never post codes, raw traces, EIDs or ICCIDs in issues.

```sh
sudo ./esim --exclusive install
sudo ./esim --exclusive enable
```

Installation requires typing INSTALL and checks for a newly listed profile. If a download fails, list profiles again before retrying a potentially single-use code. Enabling a profile can disconnect another profile. Type USE after verification to remain on the eSIM slot when starting from slot 0. Configure the cellular connection and carrier APN separately in Ubuntu if needed.

## Recovery

If interrupted during pass-through, check normal mode first. Return to the physical SIM only if that is the desired slot.

```sh
sudo ./esim restore-modem
sudo ./esim slot0
sudo ./esim diagnose
```

A SELECT failure or status 6999 outside pass-through was observed on the tested modem. Try the exclusive list command above. The separate manager-test action can change the modem's persistent built-in LPA setting. It is unnecessary for the normal workflow. If interrupted after disabling a previously enabled manager, use `sudo ./esim restore-lpa` to re-enable it.
