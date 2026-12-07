"""
YouTube Video Summarizer
------------------------
Paste a YouTube link (or a transcript), get a clean summary,
then ask follow-up questions about the video.

Built with Streamlit (the web UI) and Groq (free, fast AI).
"""

import re

import streamlit as st
from groq import Groq
from youtube_transcript_api import YouTubeTranscriptApi

# ----------------------------------------------------------------------
# Page setup
# ----------------------------------------------------------------------
st.set_page_config(page_title="YouTube Video Summarizer", page_icon="🎬", layout="wide")
st.title("🎬 YouTube Video Summarizer")

# Very long transcripts can exceed Groq's free limits, so we trim them.
MAX_CHARS = 24000


# ----------------------------------------------------------------------
# Sidebar: configuration (API key + model)
# ----------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Configuration")
    api_key = st.text_input(
        "Enter your Groq API key",
        type="password",
        help="Get a free key at https://console.groq.com/keys",
    )
    model = st.selectbox(
        "Model",
        ["llama-3.3-70b-versatile", "llama-3.1-8b-instant"],
        help="The 70b model is smarter; the 8b model is faster.",
    )
    custom_model = st.text_input(
        "Or type a different model name (optional)",
        help="Use this if a model above is ever retired.",
    )
    if custom_model.strip():
        model = custom_model.strip()

    st.markdown("---")
    if st.button("🗑️ Start over"):
        for key in ["transcript", "summary", "chat"]:
            st.session_state.pop(key, None)
        st.rerun()


# ----------------------------------------------------------------------
# Helper functions
# ----------------------------------------------------------------------
def extract_video_id(url: str):
    """Pull the 11-character video ID out of any common YouTube URL."""
    patterns = [
        r"(?:v=)([A-Za-z0-9_-]{11})",
        r"youtu\.be/([A-Za-z0-9_-]{11})",
        r"youtube\.com/shorts/([A-Za-z0-9_-]{11})",
        r"youtube\.com/embed/([A-Za-z0-9_-]{11})",
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return None


def get_transcript(video_id: str) -> str:
    """Download the video's captions and join them into one block of text."""
    try:
        # Newer versions of youtube-transcript-api
        fetched = YouTubeTranscriptApi().fetch(video_id)
        return " ".join(snippet.text for snippet in fetched)
    except AttributeError:
        # Older versions
        data = YouTubeTranscriptApi.get_transcript(video_id)
        return " ".join(item["text"] for item in data)


def ask_groq(client: Groq, messages: list, temperature: float = 0.3) -> str:
    """Send messages to Groq and return the reply text."""
    response = client.chat.completions.create(
        model=model,
        messages=messages,
        temperature=temperature,
    )
    return response.choices[0].message.content


def trim(text: str) -> str:
    """Cut very long transcripts down to a safe size."""
    if len(text) > MAX_CHARS:
        st.warning(
            f"The transcript is long, so only the first {MAX_CHARS:,} characters are used."
        )
        return text[:MAX_CHARS]
    return text


SUMMARY_PROMPT = """You are an expert at summarizing videos.
Using ONLY the transcript below, write a clean summary in exactly this format:

## Overview
(2-4 sentences: what the video is about and who it is for)

## Key Points
(5-8 bullet points with the most important ideas, facts, or steps)

## Conclusion
(2-3 sentences: the main takeaway)

Transcript:
{transcript}
"""


# ----------------------------------------------------------------------
# Input: YouTube link or pasted transcript
# ----------------------------------------------------------------------
tab_link, tab_text = st.tabs(["🔗 YouTube link", "📝 Paste transcript"])

with tab_link:
    url = st.text_input("YouTube URL", placeholder="https://www.youtube.com/watch?v=...")
    summarize_link = st.button("Summarize video", type="primary", key="btn_link")

with tab_text:
    pasted = st.text_area("Paste the transcript here", height=250)
    summarize_text = st.button("Summarize transcript", type="primary", key="btn_text")


# ----------------------------------------------------------------------
# Run the summary
# ----------------------------------------------------------------------
if summarize_link or summarize_text:
    if not api_key:
        st.error("Please enter your Groq API key in the sidebar first.")
        st.stop()

    transcript = None

    if summarize_link:
        video_id = extract_video_id(url)
        if not video_id:
            st.error("That doesn't look like a valid YouTube link.")
            st.stop()
        with st.spinner("Fetching transcript..."):
            try:
                transcript = get_transcript(video_id)
            except Exception as e:
                st.error(
                    "Couldn't get the transcript. The video may have no captions, "
                    "or YouTube blocked the request. Try the 'Paste transcript' tab instead.\n\n"
                    f"Details: {e}"
                )
                st.stop()
    else:
        if not pasted.strip():
            st.error("Please paste a transcript first.")
            st.stop()
        transcript = pasted.strip()

    transcript = trim(transcript)

    with st.spinner("Summarizing..."):
        try:
            client = Groq(api_key=api_key)
            summary = ask_groq(
                client,
                [{"role": "user", "content": SUMMARY_PROMPT.format(transcript=transcript)}],
            )
        except Exception as e:
            st.error(f"Groq error: {e}")
            st.stop()

    # Save everything so it survives Streamlit reruns
    st.session_state["transcript"] = transcript
    st.session_state["summary"] = summary
    st.session_state["chat"] = []


# ----------------------------------------------------------------------
# Show summary + follow-up chat
# ----------------------------------------------------------------------
if "summary" in st.session_state:
    st.markdown("---")
    st.subheader("📋 Summary")
    st.markdown(st.session_state["summary"])

    st.markdown("---")
    st.subheader("💬 Ask follow-up questions")

    # Show earlier messages
    for msg in st.session_state["chat"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    question = st.chat_input("Ask something about the video...")
    if question:
        if not api_key:
            st.error("Please enter your Groq API key in the sidebar.")
            st.stop()

        st.session_state["chat"].append({"role": "user", "content": question})
        with st.chat_message("user"):
            st.markdown(question)

        # The system message gives the AI the transcript as its knowledge
        system_message = {
            "role": "system",
            "content": (
                "You answer questions about a video using ONLY its transcript below. "
                "If the answer isn't in the transcript, say you don't know.\n\n"
                f"Transcript:\n{st.session_state['transcript']}"
            ),
        }

        with st.chat_message("assistant"):
            with st.spinner("Thinking..."):
                try:
                    client = Groq(api_key=api_key)
                    answer = ask_groq(client, [system_message] + st.session_state["chat"])
                except Exception as e:
                    answer = f"Groq error: {e}"
            st.markdown(answer)

        st.session_state["chat"].append({"role": "assistant", "content": answer})
