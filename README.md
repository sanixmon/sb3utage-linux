# SB3Utage for Linux x86_64 (`sb3utage-linux`)

An unofficial native **Linux x86_64** static-recompilation port of *Sengoku Basara 3 Utage* (Wii, NTSC-J, `S3HJ08`), forked from [DeZer04/sb3utage-indo](https://github.com/DeZer04/sb3utage-indo) with full Indonesian translation support, GTK4 desktop launcher, mod manager, fixed Classic Controller gamepad bindings, working cheats, and a readable F10 overlay.

The game's PowerPC code is statically recompiled ahead-of-time to native C++ and built as a Linux x86_64 executable with a Wii SDK HLE runtime and a native **GX-to-Vulkan** renderer (`aurora`). No emulator runs at runtime.

> [!IMPORTANT]
> **No game assets, disc images, or recompiled game code are included in this repository.** You must supply your own legally dumped *Sengoku Basara 3 Utage* (`S3HJ08`) Wii disc (`.iso` or `.rvz`).
>
> This is an unofficial fan project, not affiliated with or endorsed by Capcom. *Sengoku Basara*, its characters, and its logo belong to Capcom.

> **Upstream Project (Android & Translation):** [DeZer04/sb3utage-indo](https://github.com/DeZer04/sb3utage-indo) · Website: <https://dezer04.github.io/sb3utage-indo/>  
> **Dukung kreator asli & penerjemah:** [Saweria DeZer04](https://saweria.co/deozz) · [Saweria Sin-Nohara (Tekstur Indo)](https://saweria.co/SinNohara)

---

## Linux Desktop Features

- **Native Linux x86_64 Build (Vulkan + SDL3)**: Compiles cleanly on Arch / CachyOS with Clang + LLD, running directly on Wayland or X11.
- **Direct `.rvz` / `.iso` Reading**: Reads Wii RVZ/ISO dumps without requiring manual extraction.
- **GTK4 Desktop Launcher & Mod Manager**: Manage resolution, aspect ratio / widescreen 3D, FPS limit, Indonesian translation patches (`Full Patch Indo`, `Full Indo + Sin-Nohara Textures`, `Deskripsi Only`), `.sb3umod` / texture mods, and saves from a native GUI.
- **Readable Enlarged `F10` In-Game Menu**: Upgraded font & UI scaling for comfortable readability on 1080p desktop monitors.
- **Fixed Gamepad Mapping**: Proper Classic Controller layout with distinct **L1 (Guard/Parry)** and **L2 (Basara / Sengoku Drive)** bindings, plus full keyboard & controller support.
- **Working Live Cheats**: Fixed memory-hook cheats (Infinite HP, Infinite Basara, Infinite Sengoku Boost, Money, Unlock All) accessible directly in-game via `F10`.
- **Lutris & Desktop Entry Integration**: Ready for 1-click launching from Lutris or your Linux app menu.

---

## Building on Linux (Arch / CachyOS)

1. Install dependencies (`clang`, `lld`, `cmake`, `ninja`, `sdl3`, `vulkan-headers`, `vulkan-icd-loader`, `dotnet-sdk-8.0`, `python`, `python-gobject`, `gtk4`).
2. Place your legally dumped Wii disc (`.rvz` or `.iso`, `S3HJ08`) and extract `assets/utage/sys/main.dol`.
3. Generate runtime hooks (`tools/u_port.sh`), translate PowerPC → C++ (`translator/`), and build the Linux x86_64 target with CMake/Ninja (`-j4` recommended on 8 GB RAM hosts).

---

## Credits

This Linux port builds directly upon the incredible work of the original Android port and Wii static-recompilation ecosystem:

- **[DeZer04](https://github.com/DeZer04/sb3utage-indo)**: the *Sengoku Basara 3 Utage* port, upstream features (mods, RVZ fast reader, Vulkan renderer fixes, cheats), and the Indonesian translation. Support DeZer04 on [Saweria](https://saweria.co/deozz).
- **xu@shiinobu**: the *Sengoku Basara 2 Heroes* port this project is built on.
- **hikki@datfooldive**: menu and button design.
- **Sin-Nohara**: the Indonesian texture mod (*Mod TL Indo Basara 3 Utage WII*) in the Full Indo + Sin-Nohara Textures patch. Support Sin-Nohara on [Saweria](https://saweria.co/SinNohara).
- **[NSMB-Wii-Multiplayer-Recompilation](https://github.com/WitherBlitz/NSMB-Wii-Multiplayer-Recompilation)** by WitherBlitz: the runtime and app base these ports started from.
- **[WiiCompiled](https://github.com/patchzyy/Wiicompiled)** by patchzyy and contributors: the PowerPC static recompiler and Wii runtime underneath.
- **[Jude (@YlPorts)](https://github.com/YlPorts)**: draw-count and GPU optimizations.
- **[KartPad](https://github.com/chrissotraidis/kartpad)**: WiiCompiled porting & game-file import approach.
- **[aurora](https://github.com/encounter/aurora)** by Luke Street: the GX rendering and windowing backend.
- **[Dawn](https://dawn.googlesource.com/dawn)**: Google's WebGPU implementation, used by aurora.
- **[Dolphin Emulator](https://github.com/dolphin-emu/dolphin)**: Wii hardware/renderer reference, free DSP coefficient ROM, default WiiConnect24 tree, RVZ format, and Wii save (`data.bin`) format.
- **The NSMBW reverse-engineering community**: RootCubed's [NSMBW symbols](https://github.com/RootCubed/nsmbw-symbols), NSMBW decompilation, and address maps.
- **[game-icons.net](https://game-icons.net)** by Lorc, Delapouite and contributors (CC BY 3.0), and **[Roboto](https://fonts.google.com/specimen/Roboto)** by Google (Apache 2.0).
- **[DriftDroid](https://github.com/dorPXP/driftdroid)** and **[Galaxy-Android](https://github.com/OpenPort-Labs/Galaxy-Android)**: reference Wii ports.
- **sanixmon** ([`sanixmon/sb3utage-linux`](https://github.com/sanixmon/sb3utage-linux)): Linux x86_64 port & build pipeline, GTK4 desktop launcher & mod manager, L1/L2 gamepad mapping fixes, live cheats fixes, readable enlarged F10 UI, and Lutris integration (developed with AI assistance).

Bundled third-party components and licenses are listed in [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md).

---

## License

GNU General Public License v3.0 (GPLv3) — see [`LICENSE`](LICENSE) and [`THIRD-PARTY-NOTICES.md`](THIRD-PARTY-NOTICES.md).

This program comes with ABSOLUTELY NO WARRANTY. It is free software: you may redistribute and modify it under the terms of the GNU General Public License, version 3.
