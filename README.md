# TTSBOT3

Discord 음성 채널용 TTS 봇입니다 (3번 봇). `/입장` 명령어로 봇을 불러와 채팅 메시지를 음성으로 읽어 줍니다.

이 봇은 **3개**를 동시에 운영하도록 설계되었습니다 (`ttsbot`, `TTSBOT2`, `TTSBOT3`).
각 봇은 서로 다른 봇 토큰으로 실행하며, 한 봇이 사용 중이면 다른 사용자는 그 봇을
쓸 수 없으므로 나머지 봇을 이용하면 됩니다.

## 주요 기능

- **`/입장`** : 명령어를 실행한 사용자가 접속해 있는 음성 채널로 봇이 들어옵니다.
- **사용 중 잠금** : 봇이 이미 누군가에게 사용 중이면, 다른 사용자는 입장시킬 수 없습니다.
  (누가 쓰는 중인지 안내 메시지가 표시됩니다.)
- **`/퇴장`** : 봇을 입장시킨 사용자 또는 서버 관리자만 봇을 내보낼 수 있습니다.
- **TTS 큐** : 여러 메시지가 동시에 와도 겹치지 않게 순서대로 읽어 줍니다.
- **사람 메시지만 읽기** : `/입장`을 실행한 텍스트 채널에서 **사람이 보낸 일반 메시지**만
  읽습니다. 봇 메시지, 명령어 실행/결과, 시스템 메시지는 읽지 않습니다.

## 요구 사항

- Python 3.10 이상
- [FFmpeg](https://ffmpeg.org/) (음성 재생에 필요, 시스템 PATH에 있어야 함)
- Discord 봇 토큰

### 봇 권한 / 인텐트

Discord Developer Portal에서 봇에 다음을 켜 주세요.

- **Privileged Gateway Intents > MESSAGE CONTENT INTENT** (메시지를 읽어야 하므로 필수)
- 서버 초대 시 권한: `Connect`, `Speak`, `View Channel`, `Send Messages`, 슬래시 명령어 사용

## 설치 및 실행

```bash
# 1) 의존성 설치
pip install -r requirements.txt

# 2) 환경 변수 설정
cp .env.example .env
#  .env 파일을 열어 DISCORD_TOKEN 을 채워 주세요.

# 3) 실행
python bot.py
```

FFmpeg 설치 예시:

```bash
# Ubuntu / Debian
sudo apt-get install ffmpeg
# macOS (Homebrew)
brew install ffmpeg
```

## 3개 봇 운영 방법

1. Discord Developer Portal에서 **봇 애플리케이션을 3개** 만들고 각각의 토큰을 발급받습니다.
2. `ttsbot`, `TTSBOT2`, `TTSBOT3` 레포지토리를 각각 배포하고, 각 `.env`에 서로 다른
   `DISCORD_TOKEN`(과 원한다면 `BOT_NAME`)을 넣습니다.
3. 세 봇을 모두 같은 서버에 초대해 두면, 최대 3개의 음성 채널에서 동시에 사용할 수 있습니다.

## 사용법

1. 음성 채널에 먼저 입장합니다.
2. 텍스트 채널에서 `/입장` 을 실행하면 봇이 음성 채널로 들어옵니다.
3. 해당 텍스트 채널에 메시지를 보내면 봇이 읽어 줍니다.
4. 다 쓰면 `/퇴장` 으로 내보냅니다.

## 환경 변수

| 변수 | 필수 | 기본값 | 설명 |
| --- | --- | --- | --- |
| `DISCORD_TOKEN` | ✅ | - | Discord 봇 토큰 |
| `GUILD_ID` | ❌ | - | 지정 시 해당 서버에 슬래시 명령어 즉시 등록 |
| `BOT_NAME` | ❌ | `TTS 봇` | 로그/안내 메시지에 표시할 이름 |
| `MAX_TTS_CHARS` | ❌ | `200` | 한 번에 읽을 최대 글자 수 |
| `TTS_LANG` | ❌ | `ko` | gTTS 언어 코드 |
