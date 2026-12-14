# AI Co-Host

An AI-powered virtual co-host for live presentations and meetings. It acts as a scripted audience member — asking predefined questions on cue via text-to-speech, triggered either from a browser control panel or by voice recognition during a call.

Everything runs locally. No cloud APIs, no data leaves your machine.

## Use Case

You are giving a live demo or training session and want a realistic Q&A flow without needing a second person. AI Co-Host sits in your meeting as a separate "participant" and:

- Introduces itself when prompted
- Asks scripted questions in sequence when you say trigger phrases like *"was that clear?"*
- Optionally rephrases questions naturally using a local LLM (Ollama)
- Speaks with a realistic AI voice (Piper TTS)

You control everything from a browser dashboard or let voice recognition handle it hands-free.

## How It Works

```
┌─────────────────────────────────────────────────────────┐
│                    Your Browser                         │
│              http://localhost:5050                       │
│  ┌─────────────┐  ┌──────────────┐  ┌───────────────┐  │
│  │  Control     │  │   Content    │  │   Status &    │  │
│  │  Panel       │  │   Editor     │  │   Health      │  │
│  │  (buttons)   │  │  (topic,     │  │   Indicators  │  │
│  │              │  │   script,    │  │               │  │
│  │              │  │   triggers)  │  │               │  │
│  └──────┬───────┘  └──────┬───────┘  └───────────────┘  │
└─────────┼─────────────────┼─────────────────────────────┘
          │ HTTP            │ HTTP
          ▼                 ▼
┌─────────────────────────────────────────────────────────┐
│               Flask Server (web_cohost.py)              │
│                                                         │
│  ┌──────────┐   ┌──────────┐   ┌─────────────────────┐ │
│  │  Vosk    │   │  Ollama  │   │    Piper TTS        │ │
│  │  Speech  │──▶│  Local   │──▶│  Text-to-Speech     │ │
│  │  Recog.  │   │  LLM     │   │  (ONNX voice model) │ │
│  │(optional)│   │(optional)│   └──────────┬──────────┘ │
│  └──────────┘   └──────────┘              │            │
└───────────────────────────────────────────┼────────────┘
                                            │ WAV audio
                        ┌───────────────────┼────────────┐
                        │                   ▼            │
                        │  ┌──────────────────────────┐  │
                        │  │  Local Speaker (afplay /  │  │
                        │  │  paplay)                  │  │
                        │  └──────────────────────────┘  │
                        │                                │
                        │  ┌──────────────────────────┐  │
                        │  │  Virtual Audio Sink      │  │
                        │  │  (optional, Linux only)  │  │
                        │  │  → routes AI voice into  │  │
                        │  │    Google Meet / Zoom     │  │
                        │  └──────────────────────────┘  │
                        │          Audio Output          │
                        └────────────────────────────────┘

  ┌──────────────────────────────────────────────────────┐
  │              content/ (user-editable)                 │
  │                                                      │
  │  topic.txt    — context for AI rephrasing             │
  │  script.txt   — co-host name, voice, questions        │
  │  triggers.txt — Vosk trigger phrases & actions        │
  └──────────────────────────────────────────────────────┘
```

### Technology Stack

| Component | Technology | Purpose |
|-----------|-----------|---------|
| Web UI | Flask + vanilla JS | Browser-based control panel and content editor |
| Speech Recognition | Vosk (offline) | Detects trigger phrases from microphone |
| Text-to-Speech | Piper TTS (offline) | Generates natural-sounding speech from text |
| LLM (optional) | Ollama (local) | Rephrases scripted questions naturally |
| Audio Routing | PulseAudio/PipeWire | Routes AI voice into video calls (Linux) |
| Audio Playback | paplay (Linux) / afplay (macOS) | Plays generated speech |

## Security & Privacy

- **Fully offline** — no internet connection required after setup
- **No cloud APIs** — speech recognition (Vosk), TTS (Piper), and LLM (Ollama) all run locally
- **No data collection** — your scripts, topics, and audio never leave your machine
- **No accounts required** — no API keys, no tokens, no sign-ups
- **Local network only** — Flask binds to `127.0.0.1` (localhost), not accessible from other machines

## Requirements

### Hardware

- **CPU**: Any modern x86_64 or Apple Silicon (M1+)
- **RAM**: 4 GB minimum (8 GB recommended if using Ollama AI mode)
- **Disk**: ~500 MB for models and binaries
- **Microphone**: Required only for Vosk voice recognition feature

### Software

| Requirement | Fedora / RHEL | macOS |
|-------------|--------------|-------|
| Python 3.10+ | `dnf install python3` | `brew install python3` |
| PortAudio | `dnf install portaudio-devel` | `brew install portaudio` |
| PulseAudio/PipeWire | Pre-installed | Not needed |
| Ollama *(optional)* | [ollama.com](https://ollama.com) | [ollama.com](https://ollama.com) |

### Platforms

| Platform | Status |
|----------|--------|
| Fedora / RHEL | Fully supported (including virtual audio for Meet) |
| macOS (Intel & Apple Silicon) | Supported (local playback; virtual audio via BlackHole) |
| Ubuntu / Debian | Supported |

## Setup

### 1. Clone the repository

```bash
git clone https://github.com/bashforce/ai-cohost
cd ai-cohost
```

### 2. Run the setup script

```bash
./setup.sh
```

This will:
- Install system dependencies (Python, PortAudio)
- Create a Python virtual environment
- Install Python packages (Flask, Vosk, sounddevice)
- Download Piper TTS binary for your platform
- Download the Vosk speech recognition model (~40 MB)
- Download the default English voice model (~60 MB)
- Pull the Ollama base model from `Modelfile` (if Ollama is installed)
  
### 3. Customize your content

Edit the files in `content/`:

**`content/topic.txt`** — Describe the presentation topic (used by AI mode for natural rephrasing)

**`content/script.txt`** — Define your co-host:
```
[name] John
[voice] en_US-ryan-medium.onnx
[speed] 1.0

[introduction]
Hi everyone, I am John from the system admin team...

[question] What is ReaR?
Lets start with, what is rear?

[question] Best practices?
What are the best practices for using this?

[goodbye]
Thank you for the great session...
```

**`content/triggers.txt`** — Vosk trigger phrases:
```
[introduce]
can you introduce yourself

[next_question]
was that clear
is that clear

[goodbye]
thank you
```

> The setup script downloads `en_US-ryan-medium.onnx` as the default voice.
> Additional Piper voices can be downloaded from
> https://github.com/rhasspy/piper/blob/master/VOICES.md
> and placed in the project root directory.

### 4. Launch

```bash
source .venv/bin/activate
python web_cohost.py
```

Open **http://localhost:5050** in your browser.

### 5. (Linux) Set up virtual audio for Google Meet

> **Required** if you want Google Meet participants to hear the AI co-host.
> Without this, the AI voice plays only through your local speakers — remote participants won't hear it.

```bash
./pactl-ai-mic.sh
```

This creates a virtual audio pipeline that mixes your real microphone with the AI's voice into a single combined input for Google Meet.

**Google Meet settings (host):**

| Setting | Set to | Why |
|---------|--------|-----|
| **Microphone** | `Combined_Microphone_(You+AI)` | Carries both your voice and the AI co-host voice to participants |
| **Speaker** | Your default hardware output (headphones / laptop speakers) | Do **not** set this to `AI_Sink` or `Combined_Sink` — that causes a feedback loop or silence |
| **Noise cancellation** | **OFF** | Google Meet's noise cancellation filters out the AI voice since it doesn't sound like a "real" microphone signal |

> **Note:** Run `./pactl-ai-mic.sh` each time you reboot — the virtual sinks are not persistent across reboots. Run it before joining the Google Meet call.

## Usage

### Control Panel

- **Introduce** — co-host introduces itself
- **Q1, Q2, ...** — trigger specific questions
- **Next Question** — trigger the next question in sequence
- **Goodbye** — closing statement
- **Interrupt** — stop speech mid-playback
- **Vosk ON/OFF** — toggle voice recognition (hands-free mode)
- **Scripted / AI Mode** — scripted plays exact text; AI mode rephrases via Ollama

### Content Editor

Switch to the **Content Editor** tab in the browser to edit topic, script, and trigger files live. Changes are saved and reloaded instantly.

### Script Format Reference

| Tag | Purpose |
|-----|---------|
| `[name] Alex` | Co-host display name |
| `[voice] en_US-ryan-medium.onnx` | Piper voice model filename |
| `[speed] 1.0` | Speech speed (lower = faster) |
| `[introduction]` | Introduction text block |
| `[question] Label` | Question with a short label for the UI button |
| `[goodbye]` | Closing statement text block |

### Triggers Format Reference

| Section | Action |
|---------|--------|
| `[introduce]` | Triggers introduction speech |
| `[next_question]` | Triggers next question in sequence |
| `[goodbye]` | Triggers goodbye speech |

Use `{name}` in trigger phrases — it gets replaced with the co-host name from `script.txt`.

## Project Structure

```
ai-cohost/
├── web_cohost.py          # Main application (Flask + Vosk + Piper)
├── setup.sh               # One-command setup for Fedora / macOS
├── requirements.txt       # Python dependencies
├── Modelfile              # Ollama based model and parameters
├── pactl-ai-mic.sh        # Virtual audio setup (Linux only)
├── templates/
│   └── control_panel.html # Web UI
├── content/
│   ├── topic.txt          # Presentation topic context
│   ├── script.txt         # Co-host name, voice, questions
│   └── triggers.txt       # Vosk trigger phrases
├── model/                 # Vosk speech recognition model (downloaded)
├── piper/                 # Piper TTS binary (downloaded)
└── *.onnx                 # Voice model files (downloaded)
```


## License
This project is licensed under the [MIT License](LICENSE).
