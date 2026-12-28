
import streamlit as st
import subprocess
import tempfile
from pathlib import Path
import imageio_ffmpeg
from faster_whisper import WhisperModel

st.set_page_config(
    page_title="ClipAI",
    page_icon="🎬",
    layout="wide"
)

st.title("🎬 ClipAI")
st.subheader("Turn long videos into short viral-style clips")

video = st.file_uploader(
    "Upload a video you have permission to edit",
    type=["mp4", "mov", "webm"]
)

length = st.selectbox(
    "Clip length (seconds)", [30, 45, 60]
)

count = st.selectbox(
    "Number of clips", [3, 5, 10]
)

@st.cache_resource
def load_model():
    return WhisperModel(
        "base", device="cpu", compute_type="int8"
    )

if video:
    st.video(video)

if st.button("Generate Clips", type="primary"):
    if not video:
        st.warning("Upload a video first.")
    else:
        try:
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder) / "input.mp4"
                source.write_bytes(video.getvalue())

                with st.spinner("AI is analyzing your video..."):
                    model = load_model()
                    segments, info = model.transcribe(str(source))
                    segments = list(segments)

                    candidates = []

                    for seg in segments:
                        start = max(0, seg.start)
                        end = start + length

                        if end <= info.duration:
                            score = len(seg.text.split())
                            candidates.append((score, start))

                    candidates.sort(reverse=True)

                    selected = []
                    for score, start in candidates:
                        if all(abs(start-s) >= length for s in selected):
                            selected.append(start)
                        if len(selected) >= count:
                            break

                    results = []
                    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

                    for i, start in enumerate(selected):
                        output = Path(folder) / f"clip_{i+1}.mp4"

                        subprocess.run([
                            ffmpeg, "-y",
                            "-ss", str(start),
                            "-i", str(source),
                            "-t", str(length),
                            "-vf",
                            "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920",
                            "-c:v", "libx264",
                            "-preset", "veryfast",
                            "-c:a", "aac",
                            "-movflags", "+faststart",
                            str(output)
                        ], check=True, capture_output=True)

                        results.append(output.read_bytes())

                    st.session_state["clips"] = results

        except Exception as e:
            st.error(str(e))

for i, clip in enumerate(st.session_state.get("clips", [])):
    st.subheader(f"Clip {i+1}")
    st.video(clip)
    st.download_button(
        f"Download Clip {i+1}",
        clip,
        file_name=f"ClipAI_{i+1}.mp4",
        mime="video/mp4"
    )
