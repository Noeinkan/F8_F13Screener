"""
Telegram bot command handler (two-way control via long-polling).

Runs in a daemon thread alongside the SEC polling loop.
Commands: /start, /stop, /status, /refresh, /rescan, /help
Only accepts messages from the authorized chats.

This process is the ONLY reader of the shared bot (@noein_alpha_alerts_bot):
Telegram hands each update to one getUpdates caller, and a second one gets
HTTP 409. F9 and the F2 alpha digest only send, so the commands that reach
them (/refresh, /rescan) are dispatched from here through the shell scripts
in deploy/, which hold the server paths.
"""
import html
import logging
import os
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Optional, Tuple

import requests

logger = logging.getLogger(__name__)

_SUPPORTED_COMMANDS = {'/start', '/stop', '/status', '/refresh', '/rescan', '/help'}

# Plain words typed in the chat, without the slash. Only the first word of the
# message counts, so "refresh please" works and a sentence that merely
# contains the word does not.
_ALIASES = {
    'refresh': '/refresh',
    'aggiorna': '/refresh',
    'rescan': '/rescan',
    'rianalizza': '/rescan',
    'status': '/status',
    'stato': '/status',
    'help': '/help',
    'aiuto': '/help',
}

DEPLOY_DIR = Path(__file__).resolve().parents[2] / 'deploy'
ACTION_SCRIPTS = {
    '/refresh': DEPLOY_DIR / 'chat-refresh.sh',
    '/rescan': DEPLOY_DIR / 'chat-rescan.sh',
}
# Long enough for the slowest /refresh step (the alpha digest reads two
# databases); /rescan hands the ingest to systemd and returns in seconds.
SCRIPT_TIMEOUT_S = 600
_REPLY_TAIL_CHARS = 1200

ScriptRunner = Callable[[Path], Tuple[int, str]]


def command_chat_ids_from_env() -> list:
    """Extra chats allowed to send commands (comma-separated), e.g. the
    owner's private chat with the bot. Env first, config_secret.py second,
    like the bot token; the value is a personal Telegram id, so it is never
    committed."""
    raw = os.getenv('TELEGRAM_COMMAND_CHAT_IDS', '')
    if not raw.strip():
        try:
            import config_secret as _secret  # type: ignore[import-not-found]
            raw = str(getattr(_secret, 'TELEGRAM_COMMAND_CHAT_IDS', '') or '')
        except ImportError:
            raw = ''
    return [part.strip() for part in raw.split(',') if part.strip()]


def parse_command(text: str) -> Optional[str]:
    """'/Refresh@bot', 'refresh' and 'aggiorna ora' all give '/refresh'."""
    words = (text or '').strip().lower().split()
    if not words:
        return None
    word = words[0].split('@')[0]
    if word.startswith('/'):
        return word if word in _SUPPORTED_COMMANDS else None
    return _ALIASES.get(word)


def run_script(path: Path) -> Tuple[int, str]:
    """Run one deploy/chat-*.sh and return (exit code, combined output)."""
    if not path.exists():
        return 127, f'{path.name} non trovato su questa macchina'
    try:
        done = subprocess.run(
            ['bash', str(path)],
            capture_output=True,
            text=True,
            timeout=SCRIPT_TIMEOUT_S,
        )
    except subprocess.TimeoutExpired:
        return 124, f'{path.name} oltre {SCRIPT_TIMEOUT_S}s, interrotto'
    except OSError as exc:
        return 126, f'{path.name} non avviabile: {exc}'
    return done.returncode, (done.stdout or '') + (done.stderr or '')


class _ConflictError(Exception):
    """Raised when Telegram returns 409 (another getUpdates session is active)."""


class _UnauthorizedError(Exception):
    """Raised when Telegram returns 401 (invalid or revoked bot token)."""


class TelegramCommandHandler:
    """
    Long-polls Telegram getUpdates and dispatches the commands above.

    pause_event: when set, the SEC polling loop should pause.
    """

    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        pause_event: threading.Event,
        last_check_ref: Optional[list] = None,
        check_now_event: Optional[threading.Event] = None,
        command_chat_ids: Iterable[str] = (),
        script_runner: ScriptRunner = run_script,
        run_in_thread: bool = True,
    ):
        self.bot_token = bot_token
        self.chat_id = str(chat_id)
        self.allowed_chat_ids = {self.chat_id, *(str(c) for c in command_chat_ids)}
        self.pause_event = pause_event
        self.check_now_event = check_now_event
        # Mutable container so main loop can update the timestamp in-place:
        # last_check_ref[0] = datetime | None
        self.last_check_ref = last_check_ref or [None]
        self.script_runner = script_runner
        self.run_in_thread = run_in_thread
        self._busy = {name: threading.Lock() for name in ACTION_SCRIPTS}
        self._base_url = f'https://api.telegram.org/bot{bot_token}'
        self._offset: Optional[int] = None
        self._thread: Optional[threading.Thread] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        """Start the command listener thread (daemon, non-blocking)."""
        self._thread = threading.Thread(
            target=self._poll_loop,
            name='telegram-commands',
            daemon=True,
        )
        self._thread.start()
        logger.info('Telegram command handler avviato')

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _delete_webhook(self) -> None:
        try:
            resp = requests.post(f'{self._base_url}/deleteWebhook', timeout=10)
            if resp.status_code == 200:
                logger.info('Webhook eliminato, getUpdates attivo')
            elif resp.status_code == 401:
                raise _UnauthorizedError()
            else:
                logger.warning(f'deleteWebhook HTTP {resp.status_code}')
        except _UnauthorizedError:
            raise
        except requests.exceptions.RequestException as e:
            logger.warning(f'deleteWebhook failed: {e}')

    def _poll_loop(self) -> None:
        try:
            self._delete_webhook()
        except _UnauthorizedError:
            logger.warning(
                'Telegram bot non autorizzato (HTTP 401). '
                'Comandi Telegram disabilitati su questo processo.'
            )
            return

        _409_warned = False
        while True:
            try:
                updates = self._get_updates(timeout=30)
                _409_warned = False
                for update in updates:
                    self._offset = update['update_id'] + 1
                    self._dispatch(update)
            except _UnauthorizedError:
                logger.warning(
                    'getUpdates HTTP 401 — token bot Telegram non valido. '
                    'Comandi Telegram disabilitati su questo processo.'
                )
                return
            except _ConflictError:
                if not _409_warned:
                    logger.warning(
                        'getUpdates HTTP 409 — un\'altra istanza del bot è già attiva '
                        '(VPS?). Comandi Telegram disabilitati su questo processo.'
                    )
                    _409_warned = True
                time.sleep(60)
            except Exception as e:
                logger.warning(f'Telegram command poll error: {e}')
                time.sleep(5)

    def _get_updates(self, timeout: int = 30) -> list:
        params = {'timeout': timeout, 'allowed_updates': ['message']}
        if self._offset is not None:
            params['offset'] = self._offset
        try:
            resp = requests.get(
                f'{self._base_url}/getUpdates',
                params=params,
                timeout=timeout + 5,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data.get('result', [])
            if resp.status_code == 401:
                raise _UnauthorizedError()
            if resp.status_code == 409:
                raise _ConflictError()
            logger.warning(f'getUpdates HTTP {resp.status_code}')
        except (_ConflictError, _UnauthorizedError):
            raise
        except requests.exceptions.RequestException as e:
            logger.warning(f'getUpdates request failed: {e}')
        return []

    def _dispatch(self, update: dict) -> None:
        msg = update.get('message') or update.get('edited_message')
        if not msg:
            return

        # Security: only accept messages from the authorized chats. The id is
        # logged so the owner can read their private chat id from the journal
        # and add it to TELEGRAM_COMMAND_CHAT_IDS.
        chat_id = str(msg.get('chat', {}).get('id', ''))
        if chat_id not in self.allowed_chat_ids:
            logger.warning(f'Comando da chat non autorizzato: {chat_id}')
            return

        command = parse_command(msg.get('text') or '')
        if command is None:
            return

        if command == '/stop':
            self.pause_event.set()
            self._reply('⏸ <b>Polling in pausa.</b>\nManda /start per riprendere.', chat_id)
            logger.info('Polling SEC messo in pausa via Telegram')

        elif command == '/start':
            self.pause_event.clear()
            if self.check_now_event:
                self.check_now_event.set()
            self._reply('▶ <b>Polling ripreso.</b> Controllo in corso...', chat_id)
            logger.info('Polling SEC ripreso via Telegram — check immediato')

        elif command == '/status':
            state = '⏸ In pausa' if self.pause_event.is_set() else '▶ Attivo'
            last = self.last_check_ref[0]
            last_str = last.strftime('%d/%m/%Y %H:%M:%S') if last else 'N/D'
            self._reply(
                f'📡 <b>Stato:</b> {state}\n'
                f'🕐 <b>Ultimo check:</b> {last_str}',
                chat_id,
            )

        elif command == '/refresh':
            self._start_action(
                '/refresh',
                chat_id,
                '🔄 <b>Rimando l\'ultimo stato</b> nel canale: screener 13F, '
                'riepilogo Congress, alpha digest…',
            )

        elif command == '/rescan':
            if self.check_now_event and not self.pause_event.is_set():
                self.check_now_event.set()
            self._start_action(
                '/rescan',
                chat_id,
                '🔍 <b>Analisi completa avviata:</b> controllo SEC adesso, poi '
                'ingest Congress e alpha digest. I risultati arrivano nel canale '
                'tra qualche minuto, solo se c\'è qualcosa di nuovo.',
            )

        elif command == '/help':
            self._reply(
                '📋 <b>Comandi disponibili</b> (anche senza la barra):\n'
                '/refresh — rimanda nel canale l\'ultimo stato, anche se già visto\n'
                '/rescan — rifà l\'analisi: SEC, Congress, alpha digest\n'
                '/status — mostra stato corrente\n'
                '/start — riprende il polling SEC\n'
                '/stop — mette in pausa il polling SEC\n'
                '/help — mostra questo messaggio',
                chat_id,
            )

    def _start_action(self, command: str, chat_id: str, ack: str) -> None:
        lock = self._busy[command]
        # One run per action at a time: a double tap must not send everything twice.
        if not lock.acquire(blocking=False):
            self._reply(f'⏳ {command} è già in corso, aspetta che finisca.', chat_id)
            return
        self._reply(ack, chat_id)
        if self.run_in_thread:
            threading.Thread(
                target=self._run_action,
                args=(command, chat_id, lock),
                name=f'telegram{command.replace("/", "-")}',
                daemon=True,
            ).start()
        else:
            self._run_action(command, chat_id, lock)

    def _run_action(self, command: str, chat_id: str, lock: threading.Lock) -> None:
        try:
            started = datetime.now()
            rc, output = self.script_runner(ACTION_SCRIPTS[command])
            seconds = (datetime.now() - started).total_seconds()
            logger.info('%s finito con rc=%s in %.0fs', command, rc, seconds)
            tail = output.strip()[-_REPLY_TAIL_CHARS:]
            head = (
                f'✅ <b>{command} fatto</b> ({seconds:.0f}s)'
                if rc == 0
                else f'⚠️ <b>{command} finito con errori</b> (codice {rc})'
            )
            self._reply(f'{head}\n<pre>{html.escape(tail)}</pre>' if tail else head, chat_id)
        except Exception as exc:  # the listener thread must survive any failure
            logger.exception('%s fallito', command)
            self._reply(f'⚠️ <b>{command} fallito:</b> {html.escape(str(exc))}', chat_id)
        finally:
            lock.release()

    def _reply(self, text: str, chat_id: Optional[str] = None) -> None:
        try:
            requests.post(
                f'{self._base_url}/sendMessage',
                data={
                    'chat_id': chat_id or self.chat_id,
                    'text': text,
                    'parse_mode': 'HTML',
                    'disable_web_page_preview': True,
                },
                timeout=10,
            )
        except requests.exceptions.RequestException as e:
            logger.warning(f'Reply failed: {e}')
