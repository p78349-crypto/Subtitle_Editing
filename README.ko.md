# Subtitle_Editing v0.3

AI 읽기 및 더빙을 위한 문장·어감 교정, TTS 미리듣기, 자막 타임라인 동기화(Whisper/TTS) 및 `.srt` / `.vtt` / `.wav` 내보내기를 지원하는 Python GUI 도구입니다.

## 주요 기능

- **자유 문장 교정 & 호흡 정렬**: 줄 나누기·합치기·쉼표 토글, 실행 취소/다시 실행(`Ctrl+Z` / `Ctrl+Y`) 및 단축키 지원.
- **TTS 미리듣기 & 목소리 관리**: Edge-TTS / Windows TTS / 로컬 음성 프로필 기반 배속·간격 조절 재생.
- **타임라인 동기화 & 내보내기**: TTS 길이 또는 Whisper 기반 자동 싱크, 겹침 검사, `.srt` / `.vtt` / `.wav` 저장.
- **15개국어 & 5종 테마 & 라운드 버튼**: 상단에서 15개 언어 및 5종 테마(세피아 · 다크 · 라이트 · 노드 오로라 · 웜 차콜)를 즉시 전환합니다.

## Windows 단독 실행

[Releases](https://github.com/p78349-crypto/Subtitle_Editing/releases)에서 `SubtitleEditing.exe`를 내려받아 바로 실행하세요. Python이나 별도 패키지 설치가 필요 없습니다.
Whisper 가사/싱크 모델은 포함되지 않으며, 첫 Whisper 싱크 시 `large-v3-turbo`가 자동 다운로드됩니다. 로그는 실행 파일 옆 `logs\` 폴더에 저장됩니다.

## 소스 코드로 실행

```bash
pip install -r requirements.txt
python app.py
```

단독 EXE를 직접 빌드하려면 PyInstaller를 설치한 뒤 `powershell -File packaging_se\build.ps1`을 실행하세요.

### Whisper 모델 다운로드 (선택)
별도 설정 없이 첫 Whisper 싱크 시 `large-v3-turbo`가 자동 다운로드되며, 아래 명령으로 로컬 모델 폴더에 미리 내려받을 수도 있습니다:
```bash
python -m core.download_model
```

## 라이선스

CC BY-NC-SA 4.0 라이선스에 따라 배포됩니다. 개인 및 연구용으로는 무료이며, 상업적 활용 및 독점적 재배포는 금지됩니다.
