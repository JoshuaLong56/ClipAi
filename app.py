import streamlit as st
import subprocess
import tempfile
import zipfile
import io
import re
from pathlib import Path
from urllib.parse import urlparse
import imageio_ffmpeg
import yt_dlp
from faster_whisper import WhisperModel

st.set_page_config(
    page_title="ClipAI Studio",
    page_icon="🎬",
    layout="wide"
)

st.title("🎬 ClipAI Studio")
st.subheader("Turn long videos into TikTok-ready clips")

method = st.radio(
    "Video source",
    ["YouTube Link", "Upload Video"],
    horizontal=True
)

url = ""
video = None

if method == "YouTube Link":
    url = st.text_input(
        "Paste your YouTube link",
        placeholder="https://www.youtube.com/watch?v=..."
    )
else:
    video = st.file_uploader(
        "Upload your video",
        type=["mp4", "mov", "webm"]
    )

permission = st.checkbox(
    "I own this video or have permission to download and edit it."
)

col1, col2 = st.columns(2)

with col1:
    length = st.selectbox(
        "Clip length", [30, 45, 60]
    )

with col2:
    count = st.selectbox(
        "Number of clips", [3, 5, 10]
    )

captions = st.checkbox(
    "Add automatic captions", value=True
)

@st.cache_resource
def load_model():
    return WhisperModel(
        "base", device="cpu", compute_type="int8"
    )

def timestamp(seconds):
    ms = max(0, int(seconds * 1000))
    return (
        f"{ms // 3600000:02}:"
        f"{ms // 60000 % 60:02}:"
        f"{ms // 1000 % 60:02},"
        f"{ms % 1000:03}"
    )

def make_captions(segments, start, end, path):
    lines = []
    n = 1

    for seg in segments:
        a = max(seg.start, start)
        b = min(seg.end, end)

        if b > a:
            lines.extend([
                str(n),
                f"{timestamp(a-start)} --> {timestamp(b-start)}",
                seg.text.strip(),
                ""
            ])
            n += 1

    path.write_text(
        "\n".join(lines), encoding="utf-8"
    )

if st.button("🚀 Generate AI Clips", type="primary"):

    st.session_state["results"] = []

    if not permission:
        st.warning("Please confirm video permission.")

    elif not url and video is None:
        st.warning("Add a video first.")

    else:
        try:
            with tempfile.TemporaryDirectory() as folder:
                folder = Path(folder)
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

                if method == "YouTube Link":
                    host = urlparse(url).hostname

                    if host not in [
                        "youtube.com",
                        "www.youtube.com",
                        "m.youtube.com",
                        "youtu.be"
                    ]:
                        raise ValueError(
                            "Please enter a valid YouTube link."
                        )

                    with st.spinner("Retrieving video..."):
                        options = {
                            "format": "bv*[height<=720]+ba/b[height<=720]/b",
                            "ffmpeg_location": ffmpeg,
                            "merge_output_format": "mp4",
                            "outtmpl": str(folder / "source.%(ext)s"),
                            "noplaylist": True,
                            "max_filesize": 200000000,
                            "socket_timeout": 30,
                            "match_filter": yt_dlp.utils.match_filter_func(
                                "duration <= 900"
                            )
                        }

                        with yt_dlp.YoutubeDL(options) as ydl:
                            ydl.download([url])

                        files = [
                            p for p in folder.glob("source.*")
                            if p.suffix in (".mp4", ".webm", ".mkv", ".mov")
                            ]

                        if not files:
                            raise ValueError(
                                "Video unavailable or exceeds the limits."
                            )

                        source = files[0]

                else:
                    source = folder / "source.mp4"
                    source.write_bytes(video.getvalue())

                st.info("AI is analyzing the video...")

                model = load_model()
                segments, info = model.transcribe(
                    str(source), vad_filter=True
                )
                segments = list(segments)

                if info.duration < length:
                    raise ValueError(
                        "Video is shorter than the selected clip length."
                    )

                if info.duration > 900:
                    raise ValueError(
                        "Please use a video under 15 minutes."
                    )

                keywords = [
                    "crazy", "secret", "insane",
                    "amazing", "truth", "never",
                    "best", "worst", "mistake",
                    "money", "why", "how"
                ]

                candidates = []

                for seg in segments:
                    start = max(0, seg.start)
                    end = start + length

                    if end > info.duration:
                        continue

                    text = " ".join(
                        s.text for s in segments
                        if s.end > start and s.start < end
                    ).lower()

                    words = re.findall(r"\b\w+\b", text)

                    score = len(words) + sum(
                        words.count(k) * 5
                        for k in keywords
                    )

                    candidates.append((score, start))

                candidates.sort(reverse=True)

                selected = []

                for score, start in candidates:
                    if score > 0 and all(
                        abs(start-s) >= length
                        for _, s in selected
                    ):
                        selected.append((score, start))

                    if len(selected) >= count:
                        break

                if not selected:
                    raise ValueError(
                        "No suitable speaking moments found."
                    )

                results = []
                progress = st.progress(0)

                for i, (score, start) in enumerate(selected):

                    output = folder / f"ClipAI_{i+1}.mp4"
                    subtitle = folder / f"captions_{i+1}.srt"

                    filters = (
                        "scale=720:1280:"
                        "force_original_aspect_ratio=increase,"
                        "crop=720:1280,setsar=1"
                    )

                    if captions:
                        make_captions(
                            segments, start,
                            start + length, subtitle
                        )

                        filters += (
                            f",subtitles={subtitle.name}:"
                            "force_style='FontSize=18,"
                            "Bold=1,Outline=2,"
                            "Alignment=2,MarginV=35'"
                        )

                    subprocess.run([
                        ffmpeg, "-y",
                        "-ss", str(start),
                        "-i", str(source),
                        "-t", str(length),
                        "-vf", filters,
                        "-c:v", "libx264",
                        "-preset", "ultrafast",
                        "-crf", "24",
                        "-c:a", "aac",
                        "-movflags", "+faststart",
                        str(output)
                    ], cwd=str(folder),
                       check=True,
                       capture_output=True)

                    results.append({
                        "name": output.name,
                        "data": output.read_bytes(),
                        "score": score,
                        "start": start
                    })

                    progress.progress(
                        (i + 1) / len(selected)
                    )

                st.session_state["results"] = results
                st.success(
                    f"Created {len(results)} clips!"
                )

        except subprocess.CalledProcessError as e:
            st.error(
                e.stderr.decode(
                    errors="replace"
                )[-1500:]
            )

        except Exception as e:
            st.error(str(e))

results = st.session_state.get("results", [])

if results:
    st.header("Your AI Clips")

    for i, result in enumerate(results):
        st.subheader(f"Clip {i+1}")

        st.caption(
            f"Highlight score: {result['score']} | "
            f"Starts at {result['start']:.0f} seconds"
        )

        st.video(result["data"])

        st.download_button(
            f"Download Clip {i+1}",
            result["data"],
            file_name=result["name"],
            mime="video/mp4"
        )

    archive = io.BytesIO()

    with zipfile.ZipFile(archive, "w") as z:
        for result in results:
            z.writestr(
                result["name"], result["data"]
            )

    st.download_button(
        "📦 Download All Clips",
        archive.getvalue(),
        file_name="ClipAI_Clips.zip",
        mime="application/zip"
    )
