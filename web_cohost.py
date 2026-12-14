import json
import os
import platform
import queue
import shutil
import subprocess
import tempfile
import threading
import time

from flask import Flask, render_template, jsonify, request

try:
    import sounddevice as sd
    HAS_SOUNDDEVICE = True
except (ImportError, OSError):
    HAS_SOUNDDEVICE = False

try:
    from vosk import Model, KaldiRecognizer
    HAS_VOSK = True
except ImportError:
    HAS_VOSK = False

IS_MACOS = platform.system() == "Darwin"
IS_LINUX = platform.system() == "Linux"

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONTENT_DIR = os.path.join(SCRIPT_DIR, "content")
VOSK_MODEL_DIR = os.path.join(SCRIPT_DIR, "model")
TEMP_WAV = os.path.join(tempfile.gettempdir(), "cohost_speech.wav")
FLASK_PORT = 5050
def find_piper():
    bundled = os.path.join(SCRIPT_DIR, "piper", "piper")
    if os.path.isfile(bundled) and os.access(bundled, os.X_OK):
        return bundled
    return shutil.which("piper")


def find_audio_player():
    if IS_MACOS:
        return shutil.which("afplay")
    return shutil.which("paplay") or shutil.which("aplay")


def detect_virtual_sink():
    if not IS_LINUX:
        return None
    try:
        result = subprocess.run(
            ["pactl", "list", "sinks", "short"],
            capture_output=True, text=True, timeout=5,
        )
        if "AI_Sink" in result.stdout:
            return "AI_Sink"
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


PIPER_BINARY = find_piper()
AUDIO_PLAYER = find_audio_player()
VIRTUAL_SINK = detect_virtual_sink()


def parse_ollama_model():
    modelfile = os.path.join(SCRIPT_DIR, "Modelfile")
    if not os.path.isfile(modelfile):
        return "cohost"
    with open(modelfile) as f:
        for line in f:
            if line.strip().startswith("FROM "):
                return line.strip().split(None, 1)[1]
    return "cohost"


OLLAMA_MODEL = parse_ollama_model()


def load_triggers(filepath):
    triggers = {"introduce": [], "next_question": [], "goodbye": []}
    current = None
    with open(filepath) as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            if s == "[introduce]":
                current = "introduce"
            elif s == "[next_question]":
                current = "next_question"
            elif s == "[goodbye]":
                current = "goodbye"
            elif current and current in triggers:
                triggers[current].append(s)
    return triggers


def load_script(filepath):
    sections = {
        "name": "Co-Host",
        "voice": "en_US-ryan-medium.onnx",
        "speed": "1.0",
        "introduction": "",
        "questions": [],
        "labels": [],
        "goodbye": "",
    }
    current = None
    buffer = []

    def flush():
        text = " ".join(buffer)
        if current == "introduction":
            sections["introduction"] = text
        elif current == "question" and text:
            sections["questions"].append(text)
        elif current == "goodbye":
            sections["goodbye"] = text

    with open(filepath) as f:
        for line in f:
            s = line.strip()
            if s.startswith("[name]"):
                flush()
                val = s[len("[name]"):].strip()
                if val:
                    sections["name"] = val
                current = None
                buffer = []
            elif s.startswith("[voice]"):
                flush()
                val = s[len("[voice]"):].strip()
                if val:
                    sections["voice"] = val
                current = None
                buffer = []
            elif s.startswith("[speed]"):
                flush()
                val = s[len("[speed]"):].strip()
                if val:
                    sections["speed"] = val
                current = None
                buffer = []
            elif s == "[introduction]":
                flush()
                current = "introduction"
                buffer = []
            elif s.startswith("[question]"):
                flush()
                label = s[len("[question]"):].strip()
                sections["labels"].append(label)
                current = "question"
                buffer = []
            elif s == "[goodbye]":
                flush()
                current = "goodbye"
                buffer = []
            elif s:
                buffer.append(s)
        flush()
    return sections


# --- Content state (reloadable) ---

content = {}


def reload_content():
    global content
    script = load_script(os.path.join(CONTENT_DIR, "script.txt"))
    with open(os.path.join(CONTENT_DIR, "topic.txt")) as f:
        topic = f.read().strip()
    triggers = load_triggers(os.path.join(CONTENT_DIR, "triggers.txt"))
    name_lower = script["name"].lower()
    for action in triggers:
        triggers[action] = [p.replace("{name}", name_lower) for p in triggers[action]]
    content = {
        "name": script["name"],
        "voice_model": os.path.join(SCRIPT_DIR, script["voice"]),
        "speed": script["speed"],
        "introduction": script["introduction"],
        "questions": script["questions"],
        "labels": script["labels"],
        "goodbye": script["goodbye"],
        "topic": topic,
        "triggers": triggers,
    }
    state.question_index = 0


# --- App state ---

class AppState:
    def __init__(self):
        self._lock = threading.Lock()
        self.status = "ready"
        self.vosk_enabled = False
        self.mode = "scripted"
        self.question_index = 0
        self.is_speaking = False
        self.last_event = ""
        self.active_playback = []

    def get_snapshot(self):
        with self._lock:
            return {
                "status": self.status,
                "vosk_enabled": self.vosk_enabled,
                "vosk_available": HAS_VOSK and HAS_SOUNDDEVICE and os.path.isdir(VOSK_MODEL_DIR),
                "mode": self.mode,
                "question_index": self.question_index,
                "next_question_num": self.question_index + 1,
                "last_event": self.last_event,
                "name": content.get("name", "Co-Host"),
                "piper_available": PIPER_BINARY is not None,
                "audio_available": AUDIO_PLAYER is not None,
                "ollama_available": shutil.which("ollama") is not None,
                "virtual_sink": VIRTUAL_SINK is not None,
            }

    def set_status(self, status):
        with self._lock:
            self.status = status

    def set_event(self, event):
        with self._lock:
            self.last_event = event

    def toggle_vosk(self):
        with self._lock:
            self.vosk_enabled = not self.vosk_enabled
            if self.vosk_enabled:
                self.status = "listening"
            elif not self.is_speaking:
                self.status = "ready"
            return self.vosk_enabled

    def toggle_mode(self):
        with self._lock:
            self.mode = "ai" if self.mode == "scripted" else "scripted"
            return self.mode

    def acquire_speaking(self):
        with self._lock:
            if self.is_speaking:
                return False
            self.is_speaking = True
            self.status = "speaking"
            self.active_playback = []
            return True

    def release_speaking(self):
        with self._lock:
            self.is_speaking = False
            self.active_playback = []
            self.status = "listening" if self.vosk_enabled else "ready"

    def interrupt(self):
        with self._lock:
            for proc in self.active_playback:
                try:
                    proc.kill()
                except OSError:
                    pass
            self.active_playback = []

    def advance_question(self):
        with self._lock:
            idx = self.question_index
            self.question_index = (self.question_index + 1) % len(content["questions"])
            return idx

    def set_question_index(self, idx):
        with self._lock:
            self.question_index = (idx + 1) % len(content["questions"])


state = AppState()
reload_content()
audio_queue = queue.Queue()


# --- Speech ---

def speak(text):
    if not state.acquire_speaking():
        return False
    if not PIPER_BINARY or not AUDIO_PLAYER:
        print("[Error]: Piper TTS or audio player not found")
        state.release_speaking()
        return False
    try:
        print(f"\n[Speaking]: {text[:80]}...")
        subprocess.run(
            [PIPER_BINARY,
             "--model", content["voice_model"],
             "--length_scale", content["speed"],
             "--output_file", TEMP_WAV],
            input=text.encode("utf-8"),
            check=True,
            timeout=30,
        )

        playback = []

        if VIRTUAL_SINK and IS_LINUX:
            p_meet = subprocess.Popen(["paplay", f"--device={VIRTUAL_SINK}", TEMP_WAV])
            playback.append(p_meet)

        if IS_MACOS:
            p_local = subprocess.Popen(["afplay", TEMP_WAV])
        else:
            p_local = subprocess.Popen(["paplay", TEMP_WAV])
        playback.append(p_local)

        with state._lock:
            state.active_playback = playback

        for p in playback:
            p.wait(timeout=120)

        time.sleep(0.4)
        return True
    except subprocess.TimeoutExpired:
        print("[Error]: Speech timed out")
        return False
    except subprocess.CalledProcessError as e:
        print(f"[Error]: Speech failed: {e}")
        return False
    finally:
        state.release_speaking()


def get_ai_rephrased(question_topic):
    prompt = (
        f"Context about the topic being discussed:\n{content['topic']}\n\n"
        f"You are {content['name']}, attending a live meeting. "
        "Ask this next question in your own natural words. Be conversational and curious. "
        "Keep it under 2 sentences. Just output the question, nothing else:\n\n"
        + question_topic
    )
    try:
        result = subprocess.run(
            ["ollama", "run", OLLAMA_MODEL, prompt],
            capture_output=True, text=True, timeout=30,
        )
        rephrased = result.stdout.strip()
        if rephrased:
            return rephrased
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"[Ollama Error]: {e}")
    return question_topic


def dispatch_speech(text, event_label=""):
    if state.is_speaking:
        return False

    def _run():
        speak(text)
        if event_label:
            state.set_event(event_label)

    threading.Thread(target=_run, daemon=True).start()
    return True


def dispatch_question(index=None):
    if state.is_speaking:
        return False
    if index is None:
        index = state.advance_question()
    elif 0 <= index < len(content["questions"]):
        state.set_question_index(index)
    else:
        return False

    question_text = content["questions"][index]
    label = f"Q{index + 1} spoken"

    def _run():
        text = get_ai_rephrased(question_text) if state.mode == "ai" else question_text
        speak(text)
        state.set_event(label)

    threading.Thread(target=_run, daemon=True).start()
    return True


# --- Vosk listener (optional) ---

def audio_callback(indata, frames, time_info, status):
    if status:
        print(status, flush=True)
    audio_queue.put(bytes(indata))


def build_grammar():
    triggers = content.get("triggers", {})
    phrases = []
    for action_phrases in triggers.values():
        phrases.extend(action_phrases)
    phrases.append("[unk]")
    return phrases


def match_trigger(text, action):
    for phrase in content.get("triggers", {}).get(action, []):
        if phrase in text:
            return True
    return False


def vosk_listener_thread():
    model = Model(VOSK_MODEL_DIR)
    rec = KaldiRecognizer(model, 16000, json.dumps(build_grammar()))

    with sd.RawInputStream(samplerate=16000, blocksize=4000, dtype="int16",
                           channels=1, device=None, callback=audio_callback):
        print("[Vosk]: Listening on default mic")
        while True:
            try:
                data = audio_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if not state.vosk_enabled or state.is_speaking:
                continue

            if rec.AcceptWaveform(data):
                result = json.loads(rec.Result())
                text = result.get("text", "").strip()
                if not text or text == "[unk]":
                    continue

                print(f"[Vosk Detected]: '{text}'")

                if match_trigger(text, "introduce"):
                    dispatch_speech(content["introduction"], "Vosk: introduction")
                    with audio_queue.mutex:
                        audio_queue.queue.clear()
                    rec.Reset()
                elif match_trigger(text, "next_question"):
                    dispatch_question(index=None)
                    with audio_queue.mutex:
                        audio_queue.queue.clear()
                    rec.Reset()
                elif match_trigger(text, "goodbye"):
                    dispatch_speech(content["goodbye"], "Vosk: goodbye")
                    with audio_queue.mutex:
                        audio_queue.queue.clear()
                    rec.Reset()


# --- Flask ---

app = Flask(__name__)


@app.route("/")
def index():
    return render_template(
        "control_panel.html",
        questions=content["questions"],
        labels=content["labels"],
        name=content["name"],
    )


@app.route("/status")
def get_status():
    return jsonify(state.get_snapshot())


@app.route("/action/introduce", methods=["POST"])
def action_introduce():
    return jsonify({"ok": dispatch_speech(content["introduction"], "Introduction spoken")})


@app.route("/action/question/<int:n>", methods=["POST"])
def action_question(n):
    return jsonify({"ok": dispatch_question(index=n - 1)})


@app.route("/action/next", methods=["POST"])
def action_next():
    return jsonify({"ok": dispatch_question(index=None)})


@app.route("/action/goodbye", methods=["POST"])
def action_goodbye():
    return jsonify({"ok": dispatch_speech(content["goodbye"], "Goodbye spoken")})


@app.route("/action/interrupt", methods=["POST"])
def action_interrupt():
    state.interrupt()
    state.set_event("Interrupted")
    return jsonify({"ok": True})


@app.route("/toggle/vosk", methods=["POST"])
def toggle_vosk():
    new_val = state.toggle_vosk()
    if new_val:
        with audio_queue.mutex:
            audio_queue.queue.clear()
    return jsonify({"vosk_enabled": new_val})


@app.route("/toggle/mode", methods=["POST"])
def toggle_mode():
    return jsonify({"mode": state.toggle_mode()})


@app.route("/api/content", methods=["GET"])
def get_content():
    with open(os.path.join(CONTENT_DIR, "topic.txt")) as f:
        topic = f.read()
    with open(os.path.join(CONTENT_DIR, "script.txt")) as f:
        script = f.read()
    with open(os.path.join(CONTENT_DIR, "triggers.txt")) as f:
        triggers = f.read()
    return jsonify({"topic": topic, "script": script, "triggers": triggers})


@app.route("/api/content", methods=["POST"])
def save_content():
    data = request.get_json()
    if not data:
        return jsonify({"ok": False, "error": "No data"}), 400
    for name in ("topic", "script", "triggers"):
        if name in data:
            with open(os.path.join(CONTENT_DIR, f"{name}.txt"), "w") as f:
                f.write(data[name])
    reload_content()
    return jsonify({"ok": True, "name": content["name"]})


if __name__ == "__main__":
    vosk_available = HAS_VOSK and HAS_SOUNDDEVICE and os.path.isdir(VOSK_MODEL_DIR)
    if vosk_available:
        threading.Thread(target=vosk_listener_thread, daemon=True).start()

    print(f"\n{'=' * 55}")
    print(f"  AI Co-Host ({content['name']}) - Control Panel")
    print(f"  Open http://localhost:{FLASK_PORT}")
    print(f"{'=' * 55}")
    print(f"  Platform:     {'macOS' if IS_MACOS else 'Linux'}")
    print(f"  Piper TTS:    {'OK' if PIPER_BINARY else 'NOT FOUND'}")
    print(f"  Audio Player: {'OK' if AUDIO_PLAYER else 'NOT FOUND'}")
    print(f"  Virtual Sink: {VIRTUAL_SINK or 'Not configured'}")
    print(f"  Vosk STT:     {'OK' if vosk_available else 'Not available'}")
    print(f"  Ollama:       {'OK' if shutil.which('ollama') else 'Not installed'}")
    print(f"{'=' * 55}\n")

    app.run(host="127.0.0.1", port=FLASK_PORT, debug=False, use_reloader=False)
