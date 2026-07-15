"""Discord TTS 봇.

기능
----
* ``/입장`` : 명령어를 실행한 사용자가 있는 음성 채널로 봇이 입장합니다.
* 사용 중 잠금 : 봇이 이미 누군가에 의해 사용 중이면 다른 사용자는 입장시킬 수 없습니다.
* ``/퇴장`` : 봇을 입장시킨 사용자(또는 서버 관리자)만 봇을 내보낼 수 있습니다.
* TTS 큐 : 입장한 텍스트 채널의 메시지를 순서대로(겹치지 않게) 읽어 줍니다.

같은 코드를 여러 봇 계정으로 실행하면 그만큼 동시 세션을 확보할 수 있습니다.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import tempfile

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv
from gtts import gTTS

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")
# 슬래시 명령어를 즉시 등록할 테스트 서버 ID(선택). 지정하지 않으면 전역 등록(반영에 최대 1시간).
GUILD_ID = os.getenv("GUILD_ID")
# 로그 및 상태 메시지에 표시할 봇 이름.
BOT_NAME = os.getenv("BOT_NAME", "TTS 봇")
# 한 번에 읽을 최대 글자 수.
MAX_TTS_CHARS = int(os.getenv("MAX_TTS_CHARS", "200"))
# gTTS 언어 코드.
TTS_LANG = os.getenv("TTS_LANG", "ko")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(BOT_NAME)

_URL_RE = re.compile(r"https?://\S+")
_CUSTOM_EMOJI_RE = re.compile(r"<a?:\w+:\d+>")


class TTSSession:
    """길드(서버) 하나에 대한 TTS 세션 상태."""

    def __init__(self) -> None:
        self.voice_channel_id: int | None = None
        self.text_channel_id: int | None = None
        self.owner_id: int | None = None
        self.queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.player_task: asyncio.Task | None = None

    @property
    def in_use(self) -> bool:
        """봇이 현재 어떤 음성 채널을 점유하고 있는지 여부."""
        return self.voice_channel_id is not None

    def reset(self) -> None:
        self.voice_channel_id = None
        self.text_channel_id = None
        self.owner_id = None
        # 남아 있는 대기열을 비운다.
        while not self.queue.empty():
            try:
                self.queue.get_nowait()
            except asyncio.QueueEmpty:
                break


class TTSBot(commands.Bot):
    def __init__(self) -> None:
        intents = discord.Intents.default()
        intents.message_content = True  # 메시지 내용을 읽어 TTS로 변환하기 위해 필요.
        intents.voice_states = True
        super().__init__(command_prefix="!", intents=intents)

        # 길드별 세션과, 입장/퇴장 경합을 막기 위한 길드별 잠금.
        self.sessions: dict[int, TTSSession] = {}
        self.locks: dict[int, asyncio.Lock] = {}

    def session(self, guild_id: int) -> TTSSession:
        return self.sessions.setdefault(guild_id, TTSSession())

    def lock(self, guild_id: int) -> asyncio.Lock:
        return self.locks.setdefault(guild_id, asyncio.Lock())

    async def setup_hook(self) -> None:
        if GUILD_ID:
            guild = discord.Object(id=int(GUILD_ID))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            log.info("슬래시 명령어를 서버 %s에 등록했습니다.", GUILD_ID)
        else:
            await self.tree.sync()
            log.info("슬래시 명령어를 전역 등록했습니다(반영에 최대 1시간 소요).")


bot = TTSBot()


def _make_tts_file(text: str) -> str:
    """gTTS로 mp3 파일을 만들고 경로를 반환한다(동기 함수, executor에서 호출)."""
    fd, path = tempfile.mkstemp(suffix=".mp3")
    os.close(fd)
    gTTS(text=text, lang=TTS_LANG).save(path)
    return path


def _clean_text(content: str) -> str:
    """멘션/이모지/URL 등을 정리해 읽기 좋은 텍스트로 만든다."""
    text = _URL_RE.sub("링크", content)
    text = _CUSTOM_EMOJI_RE.sub("", text)
    text = text.strip()
    if len(text) > MAX_TTS_CHARS:
        text = text[:MAX_TTS_CHARS]
    return text


async def _player_loop(guild: discord.Guild, session: TTSSession) -> None:
    """세션 대기열을 소비하며 음성 채널에서 순서대로 재생한다."""
    while True:
        text = await session.queue.get()
        if text is None:  # 종료 신호.
            break

        voice_client = guild.voice_client
        if voice_client is None or not voice_client.is_connected():
            break

        path = None
        try:
            path = await asyncio.to_thread(_make_tts_file, text)
            source = discord.FFmpegPCMAudio(path)
            done = asyncio.Event()

            def _after(err: Exception | None) -> None:
                if err:
                    log.warning("재생 오류: %s", err)
                bot.loop.call_soon_threadsafe(done.set)

            voice_client.play(source, after=_after)
            await done.wait()
        except Exception:  # noqa: BLE001
            log.exception("TTS 재생 중 오류가 발생했습니다.")
        finally:
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass


@bot.event
async def on_ready() -> None:
    log.info("%s 로그인 완료: %s (id=%s)", BOT_NAME, bot.user, bot.user.id)
    await bot.change_presence(activity=discord.Game(name="/입장 으로 호출"))


@bot.tree.command(name="입장", description="TTS 봇을 현재 음성 채널로 입장시킵니다.")
async def join(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "이 명령어는 서버 안에서만 사용할 수 있습니다.", ephemeral=True
        )
        return

    user = interaction.user
    if not isinstance(user, discord.Member) or user.voice is None or user.voice.channel is None:
        await interaction.response.send_message(
            "먼저 음성 채널에 입장한 뒤 명령어를 사용해 주세요.", ephemeral=True
        )
        return

    async with bot.lock(guild.id):
        session = bot.session(guild.id)

        if session.in_use:
            if session.owner_id == user.id:
                await interaction.response.send_message(
                    "이미 봇이 입장해 있습니다.", ephemeral=True
                )
            else:
                owner = guild.get_member(session.owner_id) if session.owner_id else None
                owner_name = owner.display_name if owner else "다른 사용자"
                await interaction.response.send_message(
                    f"❌ 이 봇은 현재 **{owner_name}** 님이 사용 중입니다. "
                    "잠시 후 다시 시도하거나 다른 TTS 봇을 이용해 주세요.",
                    ephemeral=True,
                )
            return

        channel = user.voice.channel

        # 봇이 해당 음성 채널에 들어갈 권한이 있는지 먼저 확인.
        perms = channel.permissions_for(guild.me)
        if not perms.connect or not perms.speak:
            await interaction.response.send_message(
                f"❌ **{channel.name}** 채널에 대한 권한이 부족합니다. "
                "봇에게 `연결(Connect)`과 `말하기(Speak)` 권한을 부여해 주세요.",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)
        try:
            existing = guild.voice_client
            if existing and existing.is_connected():
                await existing.move_to(channel)
            else:
                await channel.connect(timeout=15.0, reconnect=True)
        except asyncio.TimeoutError:
            await interaction.followup.send(
                "❌ 음성 서버 연결이 시간 초과되었습니다. 잠시 후 다시 시도해 주세요.",
                ephemeral=True,
            )
            return
        except Exception as exc:  # noqa: BLE001
            log.exception("음성 채널 연결 실패: guild=%s channel=%s", guild.id, channel.id)
            await interaction.followup.send(
                f"❌ 음성 채널 연결에 실패했습니다: `{type(exc).__name__}: {exc}`\n"
                "서버 로그를 확인해 주세요. (PyNaCl/FFmpeg/opus 설치 여부, 봇 권한 등)",
                ephemeral=True,
            )
            return

        session.voice_channel_id = channel.id
        session.text_channel_id = interaction.channel_id
        session.owner_id = user.id
        session.player_task = bot.loop.create_task(_player_loop(guild, session))

    text_channel = interaction.channel
    await interaction.followup.send(
        f"✅ **{channel.name}** 에 입장했습니다.\n"
        f"이제 이 채널(<#{text_channel.id}>)의 메시지를 읽어 드립니다. "
        "`/퇴장` 으로 내보낼 수 있습니다.",
        ephemeral=True,
    )
    log.info("입장: guild=%s channel=%s owner=%s", guild.id, channel.id, user.id)


@bot.tree.command(name="퇴장", description="TTS 봇을 음성 채널에서 내보냅니다.")
async def leave(interaction: discord.Interaction) -> None:
    guild = interaction.guild
    if guild is None:
        await interaction.response.send_message(
            "이 명령어는 서버 안에서만 사용할 수 있습니다.", ephemeral=True
        )
        return

    async with bot.lock(guild.id):
        session = bot.session(guild.id)
        if not session.in_use:
            await interaction.response.send_message(
                "봇이 음성 채널에 들어가 있지 않습니다.", ephemeral=True
            )
            return

        user = interaction.user
        is_admin = isinstance(user, discord.Member) and user.guild_permissions.manage_channels
        if session.owner_id != user.id and not is_admin:
            await interaction.response.send_message(
                "❌ 봇을 입장시킨 사용자 또는 서버 관리자만 퇴장시킬 수 있습니다.",
                ephemeral=True,
            )
            return

        await _teardown_session(guild, session)

    await interaction.response.send_message("👋 퇴장했습니다.", ephemeral=True)
    log.info("퇴장: guild=%s user=%s", guild.id, interaction.user.id)


async def _teardown_session(guild: discord.Guild, session: TTSSession) -> None:
    """세션을 정리하고 음성 채널에서 연결을 끊는다. (lock 안에서 호출)"""
    # 플레이어 루프에 종료 신호.
    await session.queue.put(None)
    if session.player_task:
        try:
            await asyncio.wait_for(session.player_task, timeout=5)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            session.player_task.cancel()
    session.player_task = None

    voice_client = guild.voice_client
    if voice_client and voice_client.is_connected():
        await voice_client.disconnect(force=True)

    session.reset()


@bot.event
async def on_message(message: discord.Message) -> None:
    if message.guild is None:
        return

    # 사람이 직접 보낸 일반 메시지만 읽는다.
    #  - 봇/웹훅 메시지 제외(슬래시 명령어 응답, 다른 봇의 출력 등)
    #  - 시스템 메시지 제외(입장 알림, 고정 안내 등)
    #  - 명령어 응답·봇 출력은 위 조건으로 모두 걸러진다.
    if message.author.bot or message.webhook_id is not None:
        return
    if message.type not in (discord.MessageType.default, discord.MessageType.reply):
        return

    session = bot.sessions.get(message.guild.id)
    if not session or not session.in_use:
        return
    if message.channel.id != session.text_channel_id:
        return

    text = _clean_text(message.content)
    if not text:
        return

    await session.queue.put(text)


@bot.event
async def on_voice_state_update(
    member: discord.Member,
    before: discord.VoiceState,
    after: discord.VoiceState,
) -> None:
    """봇이 외부 요인으로 음성 채널에서 튕겨 나가면 사용 중 잠금을 해제한다."""
    if member.id != bot.user.id:
        return
    # 봇이 어떤 음성 채널에도 없게 된 경우.
    if before.channel is not None and after.channel is None:
        guild = before.channel.guild
        session = bot.sessions.get(guild.id)
        if session and session.in_use:
            async with bot.lock(guild.id):
                if session.player_task:
                    await session.queue.put(None)
                session.reset()
            log.info("봇이 음성 채널에서 분리되어 잠금을 해제했습니다: guild=%s", guild.id)


def _startup_checks() -> None:
    """실행 전 자주 빠뜨리는 의존성을 점검해 로그로 안내한다."""
    try:
        import nacl  # noqa: F401
    except ImportError:
        log.warning(
            "PyNaCl 이 설치되어 있지 않습니다. 음성 채널 접속이 실패합니다. "
            "'pip install -r requirements.txt' 를 실행해 주세요."
        )
    import shutil

    if shutil.which("ffmpeg") is None:
        log.warning(
            "시스템 PATH 에서 ffmpeg 를 찾을 수 없습니다. TTS 재생이 되지 않습니다. "
            "'sudo apt install ffmpeg' 로 설치해 주세요."
        )
    if not GUILD_ID:
        log.warning(
            "GUILD_ID 가 설정되지 않았습니다. 슬래시 명령어가 전역 등록되어 "
            "반영에 최대 1시간이 걸릴 수 있습니다. 테스트 중이라면 .env 에 GUILD_ID 를 넣으세요."
        )


def main() -> None:
    if not TOKEN:
        raise SystemExit(
            "환경 변수 DISCORD_TOKEN 이 설정되지 않았습니다. .env 파일을 확인해 주세요."
        )
    _startup_checks()
    bot.run(TOKEN)


if __name__ == "__main__":
    main()
