<p align="center">
  <img src="src/fusionvrm/resources/assets/fusionvrm.png" width="96" alt="FusionVRM">
</p>

# FusionVRM

**An interactive AI studio for VRM characters.**

Talk to a 3D character, generate natural motion, and direct scenes in everyday language. FusionVRM is the Linux desktop application of the [MotionAI](https://github.com/takago/MotionAI) ecosystem. AI inference runs on separately configured services.

[日本語](README.ja.md) · [Quick start](#quick-start) · [User guides](docs/user/README.md)

## Demo

[![AI Director demo](https://img.youtube.com/vi/RtXeNgq0a3Y/mqdefault.jpg)](https://www.youtube.com/watch?v=RtXeNgq0a3Y&t=60s)

AI Director creates a haunted scene and directs the character at runtime. [Watch from the beginning](https://www.youtube.com/watch?v=RtXeNgq0a3Y) (the first minute is inference) · [Earlier demo](https://www.youtube.com/watch?v=Lx7I9qF3LtU).

## Features

- **AI conversation:** real-time voice and text, lip sync, character profiles and optional camera input.
- **MotionAI:** generated and recognized motion, continuous generation, autonomous behavior and standing recovery via VRM-Motion-Engine; local VRMA playback.
- **Studio Mode:** character movement, camera control and manual motion generation from text, voice or video.
- **AI Director:** natural-language scenes with lighting, floors, backgrounds, particles, camera work, timed speech and performance; save and reuse scenes, including music-associated scenes.
- **Generative media and Boards:** asynchronous image, video and music generation, interactive Boards, lyrics and audio-reactive visuals.
- **Open integration:** OpenAI-compatible APIs, external MCP tools and a local MCP control server.

AI Director and autonomous motion are experimental; quality and timing depend on the connected services.

## Quick start

Linux/X11 (Mint or Ubuntu), Python 3.11+ (3.12 recommended), OpenGL and a user-provided VRM model are required. Basic avatar display and local VRMA playback do not require AI servers.

Install OS dependencies (see [installation guide](docs/user/installation.md) for optional audio/video packages):

```bash
sudo apt update
sudo apt install -y pipx git python3-venv pulseaudio-utils \
  libportaudio2 libxcb-cursor0 libxcb-shape0 libxcb-xinerama0 \
  libxcb-xinput0 libxkbcommon-x11-0 libegl1 libgl1 libopengl0
pipx ensurepath
```

Open a new terminal. The published repository includes the built renderer; Node.js is not needed for this installation.

```bash
pipx install git+https://github.com/takago/FusionVRM.git
fusionvrm --setup-ime
fusionvrm --init
fusionvrm --install-desktop
fusionvrm --no-monitor
```

Select your VRM file. Right-click the avatar or tray icon for settings; drag the avatar to move it, scroll to resize, and use the chat icon to open the conversation window. For migration from an older installation, see the installation guide **before** initializing.

## Connect AI services

Configure only the features you need.

| Feature | Service | Guide |
|---|---|---|
| Conversation | OpenAI-compatible Realtime API | [Realtime](docs/user/realtime.md) |
| AI Director | OpenAI-compatible Chat Completions API | [AI Director](docs/user/ai-director.md) |
| Motion | [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine) | [Motion](docs/user/motion.md) |
| Director speech | OpenAI-compatible TTS (PCM16 WAV) | [AI Director](docs/user/ai-director.md) |
| Images and videos | OpenAI-compatible Images / Videos APIs | [Media](docs/user/media.md) |
| Music and tools | Compatible MCP servers | [MCP](docs/user/mcp.md), [Media](docs/user/media.md) |

For autonomous motion and standing recovery, use a behavior-v2 Engine (v0.16.0 or a compatible newer release), and enable pose streaming and continuous recognition. Pose stream version 1 is still used. [OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) is optional; compatible services can be used directly.

## Try AI Director

Open the chat window, switch the profile at the top left to AI Director, and configure its Chat Completions URL (ending in `/v1`), model and API key. Try “Create a glowing blue floor and let golden stars drift around the character.” For body motion, configure the Engine as above and select Agent control in Studio Mode. See the [AI Director guide](docs/user/ai-director.md).

## Update and develop

For a pipx installation, quit FusionVRM before updating:

```bash
pipx upgrade fusionvrm
fusionvrm --setup-ime
```

For source development (Python, Node.js 22/npm, GNU Make and OS dependencies):

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
make
make run
```

`make` builds the renderer automatically. See [development setup](docs/development/setup.md) and [release workflow](docs/development/release.md). User settings and assets are stored separately from the checkout.

## Documentation

| User guides | Developer guides |
|---|---|
| [Installation, updates and migration](docs/user/installation.md) | [Development setup](docs/development/setup.md) |
| [Basic operation and settings](docs/user/guide.md) | [Architecture](docs/development/architecture.md) |
| [Studio Mode](docs/studio-mode.md) | [Tests and releases](docs/development/release.md) |
| [AI Director](docs/user/ai-director.md) | [Motion diagnostics](docs/development/draw-mode-diagnostics.md) |
| [Boards and media](docs/user/media.md) | [Changelog](CHANGELOG.md) |
| [Troubleshooting](docs/user/troubleshooting.md) | [All developer guides](docs/development/README.md) |

## Related projects

[MotionAI](https://github.com/takago/MotionAI) · [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine) · [OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) · [ChronoIris365](https://github.com/takago/chronoIris365).

## License and acknowledgments

Developed by TAKAGO_LAB under the [MIT License](LICENSE). Third-party libraries, models and assets retain their own terms; see [third-party notices](THIRD_PARTY_NOTICES.md). VRM avatars are not bundled.

Thanks to the developers of [Three.js](https://github.com/mrdoob/three.js), [three-vrm](https://github.com/pixiv/three-vrm), [three-procedural-locomotion](https://github.com/PabloMesquida/three-procedural-locomotion), [xpbd-body](https://github.com/opaopa6969/xpbd-body), [Text-to-VRMA](https://github.com/Kirakun0328/text-to-vrma), NVIDIA ARDY and other open-source technologies.
