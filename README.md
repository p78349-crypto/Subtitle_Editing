# Subtitle_Editing v0.3

[한국어 문서 (Korean)](./README.ko.md)

A lightweight Windows Python (Tkinter) GUI for AI sentence/breath alignment, TTS voiceover preview, timeline sync (Whisper / TTS), and `.srt` / `.vtt` / `.wav` export.

## Features

- **Sentence & Breath Alignment**: Split, merge, toggle commas, and edit tokens with undo/redo (`Ctrl+Z` / `Ctrl+Y`) and keyboard shortcuts.
- **TTS Preview & Voice Profiles**: Preview with Edge-TTS / Windows TTS / local voice cloning, adjustable speed and pause.
- **Timeline Sync & Export**: Auto-generate timelines from TTS or Whisper sync, check overlaps, and export `.srt`, `.vtt`, and `.wav`.
- **15 Languages & 5 Themes & Rounded UI**: Instant switching across 15 languages and 5 themes (Sepia, Dark, Light, Nord Aurora, Warm Charcoal) with rounded buttons.

## Quick Start

```bash
pip install -r requirements.txt
python app.py
```

### Whisper Model Setup (Optional)
On first Whisper sync, `large-v3-turbo` is downloaded automatically, or you can pre-download it locally via:
```bash
python -m core.download_model
```

## License

**Distributed under CC BY-NC-SA 4.0 License. Free for personal/research use. Commercial utilization or proprietary redistribution is strictly prohibited.**
