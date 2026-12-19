<p align="center">
  <img src="src/fusionvrm/resources/assets/fusionvrm.png" width="96" alt="FusionVRM">
</p>

# FusionVRM

**An interactive AI studio for VRM characters.**

Talk to a 3D character, generate natural motion, and direct entire scenes with everyday language. FusionVRM brings together real-time AI conversation, MotionAI, generative media, and an AI Director in a Linux desktop application.

[日本語](README.ja.md) · [Quick start](#quick-start) · [User guides (Japanese)](docs/user/README.md) · [MotionAI](https://github.com/takago/MotionAI)

## Demo

[![AI Director demo](https://img.youtube.com/vi/RtXeNgq0a3Y/mqdefault.jpg)](https://www.youtube.com/watch?v=RtXeNgq0a3Y&t=60s)

**AI Director — a haunted scene created on the fly.** The instruction was: “Create an eerie space filled with drifting ghosts. Have the character keep walking cautiously, then become startled and fall into a seated position after 30 seconds.”

The LLM generates the scene and performance instructions at runtime. The first ~60 seconds of the recording are spent waiting for inference. [Watch the performance](https://www.youtube.com/watch?v=RtXeNgq0a3Y&t=60s) · [Watch from the beginning](https://www.youtube.com/watch?v=RtXeNgq0a3Y) · [Earlier FusionVRM demo](https://www.youtube.com/watch?v=Lx7I9qF3LtU)

## Features

- **AI conversation:** voice and text chat, lip sync, character profiles and optional camera input.
- **AI Director:** generate backgrounds, glowing floors, lights, SVG particles, camera animation and timed performance cues from natural language. Generate scene tracks separately with live progress and targeted retries. Save and reuse scenes.
- **MotionAI:** generate and recognize motion, stream continuous animation and direct autonomous behavior through VRM-Motion-Engine. Play local VRMA files as well.
- **Studio Mode:** move the character, adjust the camera, and control motion using text, voice or video with compatible backends.
- **Generative media:** create images, videos and music asynchronously; display them on interactive Boards. Music Boards support lyrics and AI-generated audio-reactive visuals.
- **Open integration:** OpenAI-compatible APIs, external MCP tools, and a local MCP server for controlling FusionVRM.

AI Director and autonomous motion are experimental. Generated scenes and performances depend on the connected models and services; exact motion timing is not guaranteed.

## Quick start

**Requirements:** Linux/X11 (Linux Mint or Ubuntu), Python 3.11+ (3.12 recommended), a working OpenGL environment and your own `.vrm` model. No AI server is required for basic avatar display and local VRMA playback. AI inference runs on separately configured services.

### Install

```bash
sudo apt update
sudo apt install -y pipx git python3-venv pulseaudio-utils \
  libportaudio2 libxcb-cursor0 libxcb-shape0 libxcb-xinerama0 \
  libxcb-xinput0 libxkbcommon-x11-0 libegl1 libgl1 libopengl0
pipx ensurepath
```

Open a new terminal, then install from the repository with its prebuilt renderer:

```bash
pipx install git+https://github.com/takago/FusionVRM.git
fusionvrm --setup-ime
fusionvrm --init
fusionvrm --install-desktop
fusionvrm --no-monitor
```

Select your VRM file when prompted. Right-click the avatar or tray icon for settings. Drag the avatar to move it and use the mouse wheel to resize it. Click the chat icon to open the chat window. For voice setup, optional VoxLock speaker extraction, updates and migration, see the [installation guide](docs/user/installation.md).

### Connect AI services

Configure only the services needed for the features you want to use.

| Feature | Service | Guide |
|---|---|---|
| Voice and text conversation | OpenAI-compatible Realtime API | [Realtime](docs/user/realtime.md) |
| AI Director | OpenAI-compatible Chat Completions API | [AI Director](docs/user/ai-director.md) |
| Generated and autonomous motion | [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine) | [Motion](docs/user/motion.md) |
| Director dialogue / voice cues | OpenAI-compatible TTS (PCM16 WAV) | [AI Director](docs/user/ai-director.md) |
| Image and video generation | OpenAI-compatible Images / Videos APIs | [Media](docs/user/media.md) |
| Music and external tools | Compatible MCP servers | [MCP and music](docs/user/media.md) |

[OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) can provide a unified API entry point. It is optional when compatible services are available directly.

### Try AI Director

1. Open the chat window and click the profile area at the top left to switch to **AI Director**.
2. Open its settings and enter the Chat Completions base URL (ending in `/v1`), model and API key.
3. Try a preset or enter a request, e.g. “Create a glowing blue floor and let golden stars drift around the character.”
4. To direct body motion, configure VRM-Motion-Engine with continuous pose streaming, recognition and autonomous motion support. Use Agent control in Studio Mode.

See the [AI Director guide](docs/user/ai-director.md) for motion, speech, timelines and user controls.

## Documentation

| Using FusionVRM | Developing FusionVRM |
|---|---|
| [User guide index](docs/user/README.md) | [Developer guide index](docs/development/README.md) |
| [Installation and updates](docs/user/installation.md) | [Build from source](docs/development/setup.md) |
| [Studio and motion controls](docs/studio-mode.md) | [Architecture](docs/development/architecture.md) |
| [AI Director](docs/user/ai-director.md) | [Tests and release](docs/development/release.md) |
| [Boards and generated media](docs/user/media.md) | [Development and release history](CHANGELOG.md) |
| [Troubleshooting](docs/user/troubleshooting.md) | [Third-party notices](THIRD_PARTY_NOTICES.md) |

For development, install Python, Node.js 22/npm, GNU Make and the OS dependencies above, then:

```bash
git clone https://github.com/takago/FusionVRM.git
cd FusionVRM
make
make run
```

Source-only archives require this build step. `make` and `make install` automatically check Fcitx5 integration. `make install` installs with pipx and registers the Linux application menu; `make uninstall` removes both while preserving user data. `make release` installs and stages the distributable files; it does not commit or push. See [IME troubleshooting](docs/user/troubleshooting.md#fcitx5で日本語入力できない) if Japanese input fails.

## Related projects

- [MotionAI](https://github.com/takago/MotionAI) — platform for naturally moving 3D characters.
- [VRM-Motion-Engine](https://github.com/takago/VRM-Motion-Engine) — motion generation, recognition and autonomous behavior.
- [OpenAI-Compat-Gateway](https://github.com/takago/OpenAI-Compat-Gateway) — unified AI API gateway.
- [ChronoIris365](https://github.com/takago/chronoIris365) — continuous visual recognition and timeline records.

## License and acknowledgments

FusionVRM is developed by TAKAGO_LAB and licensed under the [MIT License](LICENSE). Third-party libraries, models and assets retain their own terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). VRM avatars are not bundled.

Thanks to the developers of [Three.js](https://github.com/mrdoob/three.js), [three-vrm](https://github.com/pixiv/three-vrm), [three-procedural-locomotion](https://github.com/PabloMesquida/three-procedural-locomotion), [xpbd-body](https://github.com/opaopa6969/xpbd-body), [Text-to-VRMA](https://github.com/Kirakun0328/text-to-vrma), NVIDIA ARDY and the other open-source technologies used by this project.
