/* Phase 1 stabilized frontend — The Aurelia Grand, Bengaluru */

const SESSION_STORAGE_KEY = "aurelia_session_id";
const API_BASE_URL = ((window.APP_CONFIG && window.APP_CONFIG.API_BASE_URL) || "").replace(/\/+$/, "");

const micBtn = document.getElementById("mic-btn");
const micIcon = document.getElementById("mic-icon");
const micVisualizer = document.getElementById("mic-visualizer");
const micStatus = document.getElementById("mic-status");
const chatArea = document.getElementById("chat-area");
const newChatBtn = document.getElementById("new-chat-btn");
const errorBanner = document.getElementById("error-banner");
const errorBannerText = document.getElementById("error-banner-text");
const errorDismissBtn = document.getElementById("error-dismiss-btn");

let isRecording = false;
let isProcessing = false;
let mediaRecorder = null;
let audioChunks = [];
let currentPlaceholderId = null;
let activeAudio = null;
let sessionId = getOrCreateSessionId();

function generateSessionId() {
  if (window.crypto && typeof window.crypto.randomUUID === "function") {
    return "sess_" + window.crypto.randomUUID().replace(/-/g, "");
  }
  return "sess_" + Date.now().toString(36) + "_" + Math.random().toString(36).slice(2, 12);
}

function getOrCreateSessionId() {
  try {
    const existing = window.localStorage.getItem(SESSION_STORAGE_KEY);
    if (existing && /^[A-Za-z0-9_-]{8,128}$/.test(existing)) {
      return existing;
    }
    const created = generateSessionId();
    window.localStorage.setItem(SESSION_STORAGE_KEY, created);
    return created;
  } catch {
    return generateSessionId();
  }
}

function resetSession() {
  if (isRecording) {
    stopRecording(true);
  }
  stopActiveAudio();
  sessionId = generateSessionId();
  try {
    window.localStorage.setItem(SESSION_STORAGE_KEY, sessionId);
  } catch {
    // ignore storage errors
  }
  chatArea.innerHTML = "";
  hideError();
  addWelcomeMessage();
}

function showError(message) {
  errorBannerText.textContent = message;
  errorBanner.hidden = false;
}

function hideError() {
  errorBanner.hidden = true;
  errorBannerText.textContent = "";
}

function setStatus(label, disabled = false) {
  micStatus.textContent = label;
  micBtn.disabled = disabled;
}

function stopActiveAudio() {
  if (activeAudio) {
    try {
      activeAudio.pause();
      activeAudio.src = "";
    } catch {
      // ignore pause errors
    }
    activeAudio = null;
  }
  if ("speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}

function pickRecorderMimeType() {
  if (typeof MediaRecorder === "undefined" || !MediaRecorder.isTypeSupported) {
    return "";
  }
  const candidates = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/ogg;codecs=opus",
    "audio/ogg",
    "audio/mp4",
  ];
  return candidates.find((type) => MediaRecorder.isTypeSupported(type)) || "";
}

function extensionForMime(mimeType) {
  const lower = (mimeType || "").toLowerCase();
  if (lower.includes("ogg")) return "audio.ogg";
  if (lower.includes("mp4") || lower.includes("m4a")) return "audio.mp4";
  if (lower.includes("wav")) return "audio.wav";
  if (lower.includes("mpeg") || lower.includes("mp3")) return "audio.mp3";
  return "audio.webm";
}

function addWelcomeMessage() {
  addMessage(
    "Welcome to The Aurelia Grand, Bengaluru. I am your AI receptionist. Tap the microphone and ask me about rooms, dining, amenities, or hotel policies.",
    "bot"
  );
}

micBtn.addEventListener("click", () => {
  if (isProcessing) return;
  if (!isRecording) startRecording();
  else stopRecording(false);
});

newChatBtn.addEventListener("click", resetSession);
errorDismissBtn.addEventListener("click", hideError);

async function startRecording() {
  hideError();
  stopActiveAudio();

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    showError("Your browser does not support microphone recording.");
    return;
  }

  isRecording = true;
  micBtn.classList.add("recording");
  micBtn.setAttribute("aria-label", "Stop recording");
  micIcon.style.display = "none";
  micVisualizer.style.display = "flex";
  setStatus("Listening... tap to send");

  currentPlaceholderId = "turn-" + Date.now();
  addMessage("Listening...", "placeholder", currentPlaceholderId);

  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
      },
    });

    const chosenMime = pickRecorderMimeType();
    const options = { audioBitsPerSecond: 128000 };
    if (chosenMime) {
      options.mimeType = chosenMime;
    }

    mediaRecorder = new MediaRecorder(stream, options);
    audioChunks = [];

    mediaRecorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        audioChunks.push(event.data);
      }
    };

    mediaRecorder.start(100);
  } catch (err) {
    showError("Microphone access denied or unavailable. Please allow microphone permission and try again.");
    removePlaceholder(currentPlaceholderId);
    stopRecording(true);
  }
}

function cleanupRecorderStream(recorder) {
  try {
    if (recorder && recorder.stream) {
      recorder.stream.getTracks().forEach((track) => track.stop());
    }
  } catch {
    // ignore track cleanup errors
  }
}

function stopRecording(abortOnly = false) {
  const recorder = mediaRecorder;
  isRecording = false;
  micBtn.classList.remove("recording");
  micBtn.setAttribute("aria-label", "Start recording voice query");
  micIcon.style.display = "";
  micVisualizer.style.display = "none";

  if (!recorder) {
    setStatus("Tap to speak");
    return;
  }

  if (abortOnly) {
    mediaRecorder = null;
    try {
      if (recorder.state !== "inactive") recorder.stop();
    } catch {
      // ignore stop errors
    }
    cleanupRecorderStream(recorder);
    setStatus("Tap to speak");
    return;
  }

  if (recorder.state !== "inactive") {
    // Attach onstop BEFORE calling stop() to prevent race conditions.
    recorder.onstop = () => {
      const actualMimeType = recorder.mimeType || "audio/webm";
      const audioBlob = new Blob(audioChunks, { type: actualMimeType });
      cleanupRecorderStream(recorder);
      mediaRecorder = null;

      if (audioBlob.size > 0) {
        sendAudioToVoiceBot(audioBlob, actualMimeType);
      } else {
        replacePlaceholder(currentPlaceholderId, "No audio was captured. Please try again.", "bot");
        setStatus("Tap to speak");
      }
    };
    recorder.stop();
  } else {
    cleanupRecorderStream(recorder);
    mediaRecorder = null;
    setStatus("Tap to speak");
  }
}

async function sendAudioToVoiceBot(audioBlob, mimeType) {
  isProcessing = true;
  setStatus("Checking hotel records...", true);
  replacePlaceholder(currentPlaceholderId, "Checking hotel records...", "placeholder");

  const formData = new FormData();
  formData.append("file", audioBlob, extensionForMime(mimeType));
  formData.append("session_id", sessionId);
  formData.append("language", "auto");
  formData.append("voice_enabled", "true");

  try {
    const endpoint = `${API_BASE_URL}/voicebot`;
    const response = await fetch(endpoint, {
      method: "POST",
      body: formData,
    });

    if (!response.ok) {
      let detail = "Voice request failed. Please try again.";
      try {
        const errBody = await response.json();
        if (errBody && errBody.detail) detail = String(errBody.detail);
      } catch {
        // keep default message
      }
      showError(detail);
      removePlaceholder(currentPlaceholderId);
      return;
    }

    const data = await response.json();

    if (data.empty_transcript) {
      replacePlaceholder(
        currentPlaceholderId,
        data.display_text || "I couldn't hear that clearly. Please try again.",
        "bot"
      );
      return;
    }

    const userTranscript = data.transcript || "[Unrecognized speech]";
    const botText = data.display_text || data.agent_response || "Sorry, I couldn't respond.";
    const speechText = data.agent_response || botText;

    replacePlaceholder(currentPlaceholderId, userTranscript, "user");
    addMessage(botText, "bot");

    if (data.audio_base64) {
      setStatus("Speaking...");
      playBase64Audio(data.audio_base64);
    } else if (data.tts_fallback) {
      setStatus("Speaking (browser voice)...");
      speakWithBrowserFallback(speechText, data.detected_language);
    }
  } catch {
    showError("Unable to reach the concierge server. Please check your connection and try again.");
    removePlaceholder(currentPlaceholderId);
  } finally {
    isProcessing = false;
    if (!activeAudio) {
      setStatus("Tap to speak", false);
    } else {
      micBtn.disabled = false;
    }
  }
}

function playBase64Audio(base64) {
  stopActiveAudio();
  try {
    const byteCharacters = atob(base64);
    const byteArray = new Uint8Array(byteCharacters.length);
    for (let i = 0; i < byteCharacters.length; i += 1) {
      byteArray[i] = byteCharacters.charCodeAt(i);
    }
    const blob = new Blob([byteArray], { type: "audio/mpeg" });
    const objectUrl = URL.createObjectURL(blob);
    const audio = new Audio(objectUrl);
    activeAudio = audio;

    const cleanup = () => {
      URL.revokeObjectURL(objectUrl);
      if (activeAudio === audio) {
        activeAudio = null;
      }
      if (!isRecording && !isProcessing) {
        setStatus("Tap to speak", false);
      }
    };

    audio.onended = cleanup;
    audio.onerror = () => {
      cleanup();
      showError("Audio playback failed. Please check your browser audio settings.");
    };

    audio.play().catch(() => {
      cleanup();
      showError("Autoplay was blocked by your browser. Tap again to listen.");
    });
  } catch {
    showError("Unable to decode audio response.");
    setStatus("Tap to speak", false);
  }
}

function speakWithBrowserFallback(text, languageHint) {
  if (!("speechSynthesis" in window) || !text) {
    setStatus("Tap to speak", false);
    return;
  }
  const utterance = new SpeechSynthesisUtterance(text);
  if (languageHint) {
    utterance.lang = languageHint;
  }
  utterance.onend = () => {
    if (!isRecording && !isProcessing) setStatus("Tap to speak", false);
  };
  utterance.onerror = () => {
    if (!isRecording && !isProcessing) setStatus("Tap to speak", false);
  };
  window.speechSynthesis.speak(utterance);
}

function addMessage(text, sender, placeholderId = null) {
  const msg = document.createElement("div");
  msg.className = `message ${sender}`;
  msg.textContent = text;
  if (placeholderId) {
    msg.dataset.placeholderId = placeholderId;
  }
  chatArea.appendChild(msg);
  chatArea.scrollTop = chatArea.scrollHeight;
}

function replacePlaceholder(placeholderId, newText, newSender) {
  const placeholder = chatArea.querySelector(`[data-placeholder-id="${placeholderId}"]`);
  if (placeholder) {
    placeholder.textContent = newText;
    placeholder.className = `message ${newSender}`;
    if (newSender !== "placeholder") {
      placeholder.removeAttribute("data-placeholder-id");
    }
    chatArea.scrollTop = chatArea.scrollHeight;
  } else {
    addMessage(newText, newSender);
  }
}

function removePlaceholder(placeholderId) {
  const placeholder = chatArea.querySelector(`[data-placeholder-id="${placeholderId}"]`);
  if (placeholder) placeholder.remove();
}

document.addEventListener("DOMContentLoaded", addWelcomeMessage);
