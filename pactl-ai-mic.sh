#!/bin/bash
# AI Co-Host PulseAudio/PipeWire setup
# Creates a combined virtual mic that carries BOTH your voice AND John's AI voice

# Clean up previous modules
pactl unload-module module-remap-source 2>/dev/null
pactl unload-module module-loopback 2>/dev/null
pactl unload-module module-null-sink 2>/dev/null

BUILTIN_MIC="alsa_input.pci-0000_c4_00.6.HiFi__Mic1__source"

# 1. AI Sink — Piper TTS output goes here
pactl load-module module-null-sink \
  sink_name=AI_Sink \
  sink_properties=device.description="AI_Speaker_Sink" \
  channel_map=front-left,front-right

# 2. Combined Sink — mixing point for your mic + John's voice
pactl load-module module-null-sink \
  sink_name=Combined_Sink \
  sink_properties=device.description="Combined_Mixing_Sink" \
  channel_map=front-left,front-right

# 3. Loopback: your real mic → Combined_Sink
pactl load-module module-loopback \
  source="$BUILTIN_MIC" \
  sink=Combined_Sink \
  latency_msec=30

# 4. Loopback: AI voice → Combined_Sink
pactl load-module module-loopback \
  source=AI_Sink.monitor \
  sink=Combined_Sink \
  latency_msec=30

# 5. Remap the combined monitor as a clean source for Google Meet
pactl load-module module-remap-source \
  master=Combined_Sink.monitor \
  source_name=Combined_Mic \
  source_properties='device.description="Combined_Microphone_(You+AI)" device.class="sound" media.class="Audio/Source"' \
  channel_map=front-left,front-right

echo ""
echo "=== Audio Routing Ready ==="
echo ""
pactl list sinks short | grep -E "AI_Sink|Combined_Sink"
pactl list sources short | grep -E "Combined_Mic|AI_Sink"
echo ""
echo "Google Meet mic: Combined_Microphone_(You+AI)"
echo "  → carries your voice AND John's voice"
echo ""
