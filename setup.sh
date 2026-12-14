#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

info()  { echo -e "${GREEN}[+]${NC} $1"; }
warn()  { echo -e "${YELLOW}[!]${NC} $1"; }
error() { echo -e "${RED}[x]${NC} $1"; }

VOSK_MODEL_URL="https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
VOICE_MODEL_URL="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/ryan/medium/en_US-ryan-medium.onnx"
VOICE_JSON_URL="https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0/en/en_US/ryan/medium/en_US-ryan-medium.onnx.json"

# --- Detect OS ---

OS="unknown"
if [[ "$OSTYPE" == "darwin"* ]]; then
    OS="macos"
    ARCH="$(uname -m)"
    if [[ "$ARCH" == "arm64" ]]; then
        PIPER_URL="https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_macos_aarch64.tar.gz"
    else
        PIPER_URL="https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_macos_x64.tar.gz"
    fi
elif [[ -f /etc/fedora-release ]] || [[ -f /etc/redhat-release ]]; then
    OS="fedora"
    PIPER_URL="https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz"
elif [[ -f /etc/debian_version ]]; then
    OS="debian"
    PIPER_URL="https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz"
else
    OS="linux"
    PIPER_URL="https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_linux_x86_64.tar.gz"
fi

echo ""
echo "=========================================="
echo "  AI Co-Host Setup"
echo "  Detected OS: $OS ($(uname -m))"
echo "=========================================="
echo ""

# --- Install system dependencies ---

info "Installing system dependencies..."

if [[ "$OS" == "macos" ]]; then
    if ! command -v brew &>/dev/null; then
        error "Homebrew not found. Install it from https://brew.sh and re-run."
        exit 1
    fi
    brew install python3 portaudio curl wget 2>/dev/null || true

elif [[ "$OS" == "fedora" ]]; then
    sudo dnf install -y python3 python3-pip python3-devel portaudio-devel \
        curl wget unzip gcc 2>/dev/null

elif [[ "$OS" == "debian" ]]; then
    sudo apt-get update
    sudo apt-get install -y python3 python3-pip python3-venv python3-dev \
        portaudio19-dev curl wget unzip gcc 2>/dev/null
else
    warn "Unknown Linux distro. Make sure python3, pip, portaudio-devel are installed."
fi

# --- Python virtual environment ---

info "Setting up Python virtual environment..."
if [[ ! -d .venv ]]; then
    python3 -m venv .venv
fi
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q
info "Python packages installed."

# --- Download Piper TTS ---

if [[ ! -x piper/piper ]] && ! command -v piper &>/dev/null; then
    info "Downloading Piper TTS..."
    PIPER_TMP="$(mktemp -d)"
    wget -q --show-progress -O "$PIPER_TMP/piper.tar.gz" "$PIPER_URL"
    tar -xzf "$PIPER_TMP/piper.tar.gz" -C "$SCRIPT_DIR"
    rm -rf "$PIPER_TMP"
    chmod +x piper/piper 2>/dev/null || true
    info "Piper TTS installed."
else
    info "Piper TTS already available."
fi

# --- Download voice model ---

if [[ ! -f en_US-ryan-medium.onnx ]]; then
    info "Downloading voice model (en_US-ryan-medium, ~60MB)..."
    wget -q --show-progress -O en_US-ryan-medium.onnx "$VOICE_MODEL_URL"
    wget -q --show-progress -O en_US-ryan-medium.onnx.json "$VOICE_JSON_URL"
    info "Voice model downloaded."
else
    info "Voice model already present."
fi

# --- Download Vosk model ---

if [[ ! -d model ]] || [[ ! -f model/final.mdl && ! -f model/am/final.mdl ]]; then
    info "Downloading Vosk speech recognition model (~40MB)..."
    VOSK_TMP="$(mktemp -d)"
    wget -q --show-progress -O "$VOSK_TMP/vosk-model.zip" "$VOSK_MODEL_URL"
    unzip -q "$VOSK_TMP/vosk-model.zip" -d "$VOSK_TMP"
    rm -rf model
    mv "$VOSK_TMP"/vosk-model-small-en-us-0.15 model
    rm -rf "$VOSK_TMP"
    info "Vosk model installed."
else
    info "Vosk model already present."
fi

# --- Ollama (optional) ---

if command -v ollama &>/dev/null; then
    OLLAMA_MODEL=$(grep -m1 '^FROM ' Modelfile 2>/dev/null | awk '{print $2}')
    if [[ -n "$OLLAMA_MODEL" ]]; then
        info "Pulling Ollama model: $OLLAMA_MODEL..."
        ollama pull "$OLLAMA_MODEL" 2>/dev/null || warn "Ollama pull failed (non-critical)."
    fi
else
    warn "Ollama not installed. AI mode will fall back to scripted mode."
    warn "Install Ollama from https://ollama.com if you want AI rephrasing."
fi

# --- Summary ---

echo ""
echo "=========================================="
echo "  Setup Complete!"
echo "=========================================="
echo ""
echo "  To launch:"
echo "    source .venv/bin/activate"
echo "    python web_cohost.py"
echo ""
echo "  Then open http://localhost:5050"
echo ""
if [[ "$OS" == "fedora" ]] || [[ "$OS" == "debian" ]] || [[ "$OS" == "linux" ]]; then
    echo "  Optional - set up virtual audio for Google Meet:"
    echo "    ./pactl-ai-mic.sh"
    echo ""
fi
