[🇧🇷 Português](README.md) · 🇺🇸 English

# Pomar Disk Utility

Internal and external disks with usage, health (S.M.A.R.T.), First Aid, mount, eject and erase USB drives.

Part of **[Pomar OS](https://github.com/Pomar-OS/pomar-os)**, which brings the Mac way of working to any computer running Ubuntu 24.04, especially old Macs. Development happens in `pomar-os`; this repository is a copy synced on every release, for anyone who wants to study or reuse just this program. The interface is in Brazilian Portuguese (in Pomar OS this app is called **Utilitário de Disco**).

![Disk Utility](https://raw.githubusercontent.com/Pomar-OS/pomar-os/main/docs/imagens/utilitario-de-disco.webp)

## What it does

- Friendly names: EFI, Macintosh HD (macOS), Recovery, Linux
- Usage bar, volume details and S.M.A.R.T. without a password
- Read-only First Aid (fsck -n), on an unmounted volume
- Erase and Partition only on removable disks, confirmed by typing the device name
- The system disk can never be erased: the rule is checked again right before acting

## Use

The easiest way is to install the whole of Pomar OS: see the [install guide](https://github.com/Pomar-OS/pomar-os/blob/main/docs/INSTALL.en.md).

To study or run just this program on Ubuntu 24.04 with KDE Plasma 5, the code is in `src/` (with `src/comum/`, the library shared by the apps). Dependencies for each app are listed in step `75-macos.sh` of pomar-os.

The names shown on screen come from the brand package (`src/comum/marca.py`).

## Tests

The `teste_*.py` files run headless (`QT_QPA_PLATFORM=offscreen`) with fake data and services.

## License and authors

GPL-3.0. Created by **Alan Grossi** and **Claude** (Anthropic), 2026.

