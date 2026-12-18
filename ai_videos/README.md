# Free AI story video pipeline (@Absoluterotters)

FLUX.1-schnell picture -> chained Wan 2.2 clips (Hugging Face ZeroGPU, free) -> ElevenLabs score + sound effects -> ffmpeg 1080x1920 video with hook title.

    pip install gradio_client httpx
    python3 -I make_video.py stories/sled_escape.json work/sled_escape

Re-run the same command each day: finished clips are kept, and it carries on until the free daily GPU allowance runs out (about 3 clips a day). Keys are injected by the cloud environment's network proxy; none are stored here.
