# Freefall assessment

- **Assessed:** 2026-12-31, by reading the source and documentation. Freefall was not installed or run.
- **Version:** [walidboulanouar/freefall](https://github.com/walidboulanouar/freefall) at `fa158a33c320` (v0.6.0, 2026-12-30), MIT. Many unrelated repositories use the same name.

## Verdict

| Approach | Decision |
| --- | --- |
| Use Freefall as the runtime | **No-go.** It has its own planner, approvals, and safety gate, so there would be two policies ([ADR 0017](../adr/0017-execution-backends-behind-the-host-contract.md)) |
| Use its Linux client as a reference for Sprint 12 | **Go.** It is the only assessed project with a documented route for GNOME on Wayland |
| Run it as an external driver | **Not now.** Its client speaks to its own brain, not to a controller interface like ours |

**Status: EXPERIMENTAL.** Nothing was run here, so no compatibility claim is made for this machine.

**Sprint 12 (2027-01-01): still not run.** The portals it relies on were tried directly in a container and work at 100% scale ([ADR 0017](../adr/0017-execution-backends-behind-the-host-contract.md)). Our own small adapter needs nothing from Freefall, and running it would add a second planner and approval system. It stays a reference.

## What matters for the EVO X3

The desktop here is GNOME 50 on Wayland. Freefall's [Linux client](https://github.com/walidboulanouar/freefall/blob/fa158a33c320/clients/README.md) documents:

| Need | Its Wayland route | Present on this machine |
| --- | --- | --- |
| Capture | ScreenCast portal and PipeWire | Portal version 5 answers |
| Pointer and keyboard | RemoteDesktop portal | Portal version 2 answers |
| Stop key | GlobalShortcuts portal, plus a stop file for desktops that refuse the shortcut | Portal version 1 answers |
| Elements | AT-SPI, private mode only | Bus answers |

Its own test notes are modest: on GNOME, only a full-screen dry run with a fake model was reported, and the RemoteDesktop portal "still need[s] live runs".

## Lessons for our Wayland driver

1. **Accessibility positions may be wrong.** GTK 4 applications on Wayland can list every element at 0,0 ([issue 3489](https://github.com/walidboulanouar/freefall/issues/3489)). Our contract prefers nodes over pixels, so the driver must reject such positions instead of clicking them.
2. **The portal cannot mask windows.** It delivers finished frames and lists no windows. Password managers are therefore not hidden on Wayland. Our contract refuses frames with an unmasked excluded window, so a full-screen Wayland capture cannot satisfy it. Capture of one chosen window can.
3. **Old frames can look current.** After a shared window is minimized, the last picture may be reused ([issue 3401](https://github.com/walidboulanouar/freefall/issues/3401)). This supports the frame time planned in ADR 0017, point 4b.
4. **Keep a stop that needs no desktop support.** A stop file worked where the shortcut could not be bound.

## Models and evidence

Freefall accepts Ollama and other local servers. Its own [benchmark page](https://github.com/walidboulanouar/freefall/blob/fa158a33c320/BENCHMARKS.md) lists the Ollama route as not measured, and its real-model table covers ten fixture tasks with cloud models only.
