import streamlit as st
import speech_recognition as sr
import threading
import time
from datetime import datetime

# ----------------------------
# 1) Helper: Pick language code
# ----------------------------
LANG_OPTIONS = {
    "English (US) - en-US": "en-US",
    "French (FR) - fr-FR": "fr-FR",
    "Arabic (Saudi) - ar-SA": "ar-SA",
    "Arabic (Egypt) - ar-EG": "ar-EG",
}

# ----------------------------
# 2) Helper: recognize using selected API
# ----------------------------
def recognize_audio(recognizer, audio, api_name, language, creds):
    """
    api_name: "Google", "Sphinx", "Wit.ai", "Bing", "IBM", "Azure"
    creds: dictionary with optional keys
    """
    if api_name == "Google":
        return recognizer.recognize_google(audio, language=language)

    if api_name == "Sphinx":
        # Offline (requires pocketsphinx installed)
        return recognizer.recognize_sphinx(audio, language=language)

    # APIs that need keys (optional)
    if api_name == "Wit.ai":
        key = creds.get("wit_key", "")
        if not key:
            raise ValueError("Wit.ai needs a server access token (wit_key).")
        return recognizer.recognize_wit(audio, key=key)

    if api_name == "Bing":
        key = creds.get("bing_key", "")
        if not key:
            raise ValueError("Bing needs a subscription key (bing_key).")
        return recognizer.recognize_bing(audio, key=key, language=language)

    if api_name == "IBM":
        username = creds.get("ibm_username", "")
        password = creds.get("ibm_password", "")
        if not username or not password:
            raise ValueError("IBM needs username + password.")
        return recognizer.recognize_ibm(audio, username=username, password=password, language=language)

    if api_name == "Azure":
        key = creds.get("azure_key", "")
        location = creds.get("azure_location", "")
        if not key or not location:
            raise ValueError("Azure needs key + location (region).")
        return recognizer.recognize_azure(audio, key=key, location=location, language=language)

    raise ValueError("Unknown API selected.")

# ----------------------------
# 3) Better error messages (single transcription)
# ----------------------------
def transcribe_once(api_name, language, creds):
    recognizer = sr.Recognizer()

    try:
        with sr.Microphone() as source:
            st.info("Listening... speak now.")
            recognizer.adjust_for_ambient_noise(source, duration=0.5)
            audio = recognizer.listen(source, timeout=5, phrase_time_limit=8)

        text = recognize_audio(recognizer, audio, api_name, language, creds)
        return {"ok": True, "text": text}

    except sr.WaitTimeoutError:
        return {"ok": False, "error": "No speech detected (timeout). Please try again."}

    except sr.UnknownValueError:
        return {"ok": False, "error": "I heard audio but couldn't understand it. Try speaking more clearly."}

    except sr.RequestError as e:
        return {"ok": False, "error": f"Network/API error: {e}. Check your internet or API availability."}

    except OSError:
        return {"ok": False, "error": "Microphone not found or not accessible. Check your mic permissions."}

    except ValueError as e:
        return {"ok": False, "error": str(e)}

    except Exception as e:
        return {"ok": False, "error": f"Unexpected error: {e}"}

# ----------------------------
# 4) Continuous listening thread (pause/resume/stop)
# ----------------------------
def continuous_listener(stop_event, pause_event, api_name, language, creds):
    recognizer = sr.Recognizer()

    try:
        mic = sr.Microphone()
    except OSError:
        st.session_state.continuous_errors.append("Microphone not found or not accessible.")
        return

    # Calibrate once
    with mic as source:
        recognizer.adjust_for_ambient_noise(source, duration=0.5)

    while not stop_event.is_set():
        if pause_event.is_set():
            time.sleep(0.2)
            continue

        try:
            with mic as source:
                audio = recognizer.listen(source, timeout=3, phrase_time_limit=6)

            text = recognize_audio(recognizer, audio, api_name, language, creds)
            st.session_state.transcript_parts.append(text)

        except sr.WaitTimeoutError:
            # No speech in this small window -> not a big error, just continue
            continue
        except sr.UnknownValueError:
            st.session_state.continuous_errors.append("Heard something but couldn't understand (in continuous mode).")
        except sr.RequestError as e:
            st.session_state.continuous_errors.append(f"Network/API error: {e}")
        except Exception as e:
            st.session_state.continuous_errors.append(f"Error: {e}")

        time.sleep(0.05)

# ----------------------------
# 5) Streamlit UI + session state init
# ----------------------------
st.title("🎙️ Improved Speech Recognition App")

if "transcript_parts" not in st.session_state:
    st.session_state.transcript_parts = []

if "continuous_errors" not in st.session_state:
    st.session_state.continuous_errors = []

if "stop_event" not in st.session_state:
    st.session_state.stop_event = threading.Event()

if "pause_event" not in st.session_state:
    st.session_state.pause_event = threading.Event()

if "worker" not in st.session_state:
    st.session_state.worker = None

# ----------------------------
# 6) Settings panel
# ----------------------------
st.subheader("Settings")

api_name = st.selectbox(
    "Choose Speech Recognition API",
    ["Google", "Sphinx", "Wit.ai", "Bing", "IBM", "Azure"]
)

lang_choice = st.selectbox("Choose language", list(LANG_OPTIONS.keys()))
language = LANG_OPTIONS[lang_choice]

custom_lang = st.text_input("Optional: custom language code (example: en-US, fr-FR, ar-SA). Leave empty to use dropdown.")
if custom_lang.strip():
    language = custom_lang.strip()

# Credentials (only shown when needed)
creds = {}
with st.expander("API credentials (only needed for some APIs)"):
    if api_name == "Wit.ai":
        creds["wit_key"] = st.text_input("Wit.ai token (wit_key)", type="password")
    elif api_name == "Bing":
        creds["bing_key"] = st.text_input("Bing key (bing_key)", type="password")
    elif api_name == "IBM":
        creds["ibm_username"] = st.text_input("IBM username")
        creds["ibm_password"] = st.text_input("IBM password", type="password")
    elif api_name == "Azure":
        creds["azure_key"] = st.text_input("Azure key", type="password")
        creds["azure_location"] = st.text_input("Azure location (region), e.g. eastus")

st.divider()

# ----------------------------
# 7) Tabs: Single vs Continuous (Pause/Resume)
# ----------------------------
tab1, tab2 = st.tabs(["🎯 Single Transcription", "⏯️ Continuous (Pause/Resume)"])

with tab1:
    st.write("Click once to record a short phrase and transcribe it.")
    if st.button("🎤 Record once"):
        result = transcribe_once(api_name, language, creds)
        if result["ok"]:
            st.success("Transcription successful!")
            st.session_state.transcript_parts.append(result["text"])
            st.write("**Transcribed:**", result["text"])
        else:
            st.error(result["error"])

with tab2:
    st.write("Start continuous listening in small chunks. You can Pause/Resume anytime.")

    colA, colB, colC = st.columns(3)

    with colA:
        if st.button("▶ Start"):
            # Start only if not running
            if st.session_state.worker is None or not st.session_state.worker.is_alive():
                st.session_state.stop_event.clear()
                st.session_state.pause_event.clear()
                st.session_state.continuous_errors.clear()

                t = threading.Thread(
                    target=continuous_listener,
                    args=(st.session_state.stop_event, st.session_state.pause_event, api_name, language, creds),
                    daemon=True
                )
                st.session_state.worker = t
                t.start()
                st.success("Continuous listening started.")

    with colB:
        if st.button("⏸ Pause"):
            st.session_state.pause_event.set()
            st.info("Paused.")

        if st.button("▶ Resume"):
            st.session_state.pause_event.clear()
            st.success("Resumed.")

    with colC:
        if st.button("⏹ Stop"):
            st.session_state.stop_event.set()
            st.session_state.pause_event.clear()
            st.warning("Stopped.")

    # Show continuous errors (if any)
    if st.session_state.continuous_errors:
        st.error("Continuous mode notes/errors:")
        for e in st.session_state.continuous_errors[-5:]:
            st.write("-", e)

st.divider()

# ----------------------------
# 8) Show full transcript + Save/Download
# ----------------------------
st.subheader("Transcript")
full_text = "\n".join(st.session_state.transcript_parts).strip()

if full_text:
    st.text_area("Your transcribed text:", full_text, height=200)
else:
    st.info("No transcript yet. Record something first.")

# Save to file on the computer running Streamlit
filename = st.text_input("Filename to save (example: transcript.txt)", "transcript.txt")

col1, col2 = st.columns(2)

with col1:
    if st.button("💾 Save to file"):
        if not full_text:
            st.warning("Nothing to save yet.")
        else:
            with open(filename, "w", encoding="utf-8") as f:
                f.write(full_text)
            st.success(f"Saved to {filename} (in the same folder as app.py).")

with col2:
    # Download button (saves on user's side)
    if full_text:
        download_name = f"transcript_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        st.download_button(
            "⬇️ Download transcript",
            data=full_text,
            file_name=download_name,
            mime="text/plain"
        )

# Clear transcript
if st.button("🧹 Clear transcript"):
    st.session_state.transcript_parts = []
    st.session_state.continuous_errors = []
    st.success("Cleared.")
