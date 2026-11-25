"""
Centralized configuration management for 13F Alert System
"""
import logging
import os
from pathlib import Path
from typing import Dict, Optional
from dataclasses import dataclass, field

from src.core.paths import (
    LAST_CHECK_FILE,
    REALTIME_DATA_DIR,
    LOGS_DIR,
    HOLDINGS_DB_FILE,
)
from src.core.poll_schedule import (
    DEFAULT_POLL_TIMES,
    DEFAULT_POLL_TIMEZONE,
    PollSchedule,
)

logger = logging.getLogger(__name__)


@dataclass
class Config:
    """Application configuration"""

    # Telegram credentials
    telegram_bot_token: str
    telegram_chat_id: str

    # SEC API
    sec_user_agent: str

    # RSS Feed
    rss_url: str = 'https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=13F-HR&count=100&output=atom'

    # Three SEC passes a day, as wall-clock times in poll_timezone.
    # America/New_York keeps 09:00 / 12:00 / 18:00 on US Eastern Time across
    # EST and EDT. The server's local timezone is not consulted.
    poll_times: str = DEFAULT_POLL_TIMES
    poll_timezone: str = DEFAULT_POLL_TIMEZONE
    # How long after a slot starts before a missing run is an alarm.
    poll_grace_minutes: int = 45
    # How often the waiting process rewrites health.json. Must be shorter
    # than health_stale_minutes or the gap between runs looks like a crash.
    liveness_interval_seconds: int = 300

    # Retry configuration
    max_retries: int = 3
    retry_delay: int = 60

    # File paths - using centralized paths.py
    base_dir: Path = Path(REALTIME_DATA_DIR).parent.parent  # Project root
    last_check_file: Path = Path(LAST_CHECK_FILE)
    daily_summary_file: Path = Path(REALTIME_DATA_DIR) / '13f_daily_summary.json'
    holdings_db: Path = HOLDINGS_DB_FILE
    log_file: Path = Path(LOGS_DIR) / '13f_alerts.log'

    # Feature flags
    auto_launch_viewer: bool = True
    enable_filtered_daily_summary: bool = False

    # Notification strategy
    # Where the React dashboard lives, used to build the deep links in alerts.
    # Alerts are headlines; the detail is one tap away in the dashboard.
    dashboard_base_url: str = 'http://127.0.0.1:5173'
    # During a filing wave dozens of funds file within hours. Batch their alerts
    # into one digest instead of sending 40+ separate messages.
    enable_digest: bool = True
    digest_days_before: int = 2
    digest_days_after: int = 7
    # Let a digest fill up for this long before sending it, so the cadence is
    # set by how fast filings arrive and not by how often the timer happens to
    # run. A burst that hits the pending cap is sent immediately.
    digest_min_age_minutes: int = 45
    digest_max_pending: int = 20
    # The daily proof-of-life message, and how late a cycle may be before the
    # reporter treats the poller as down.
    enable_heartbeat: bool = True
    heartbeat_hour: int = 8
    health_stale_minutes: int = 30
    # How many days ahead of a deadline to send the heads-up.
    reminder_days_before: int = 3
    # Minimum hours between two wave-progress messages during a wave.
    wave_progress_every_hours: int = 6

    # Submissions watcher
    submissions_recent_limit: int = 10
    submissions_request_delay_seconds: float = 1.0
    enable_atom_fallback: bool = True

    # Hedge funds filter
    hedge_funds_cik: Dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> 'Config':
        """Load configuration from environment or config_secret.py"""

        # Environment first, config_secret.py second, decided per variable.
        #
        # config_secret.py is gitignored and must stay that way: a copy holding
        # a live bot token sat in this repo's public history from 2026-05-31.
        # The environment is the deployable path (systemd Environment= or
        # EnvironmentFile=), so it wins, and a stale or half-filled file can no
        # longer mask a variable that is actually set.
        try:
            import config_secret as _secret  # type: ignore[import-not-found]
        except ImportError:
            _secret = None

        def _credential(name: str) -> Optional[str]:
            for candidate in (os.getenv(name), getattr(_secret, name, None)):
                if isinstance(candidate, str) and candidate.strip():
                    return candidate.strip()
            return None

        bot_token = _credential('TELEGRAM_BOT_TOKEN')
        chat_id = _credential('TELEGRAM_CHAT_ID')
        user_agent = _credential('SEC_USER_AGENT')

        if not bot_token or not chat_id:
            raise ValueError(
                "ERRORE: Credenziali mancanti!\n"
                "Imposta le variabili d'ambiente TELEGRAM_BOT_TOKEN e TELEGRAM_CHAT_ID,\n"
                "oppure crea il file config_secret.py (vedi config_secret.template.py).\n"
                "config_secret.py e' in .gitignore: non deve mai finire in un commit."
            )

        # Load hedge funds configuration
        try:
            from src.core.hedge_funds_config import HEDGE_FUNDS_CIK
            hedge_funds = HEDGE_FUNDS_CIK
        except ImportError:
            from hedge_funds_config import HEDGE_FUNDS_CIK
            hedge_funds = HEDGE_FUNDS_CIK

        def _env_bool(key: str, default: bool) -> bool:
            val = os.getenv(key)
            if val is None:
                return default
            return val.strip().lower() not in ('0', 'false', 'no', '')

        def _env_int(key: str, default: int) -> int:
            val = os.getenv(key)
            try:
                return int(val) if val is not None else default
            except ValueError:
                return default

        def _env_float(key: str, default: float) -> float:
            val = os.getenv(key)
            try:
                return float(val) if val is not None else default
            except ValueError:
                return default

        if os.getenv('F13F_POLL_INTERVAL_SECONDS'):
            logger.warning(
                "F13F_POLL_INTERVAL_SECONDS is ignored. The poller runs at "
                "F13F_POLL_TIMES in F13F_POLL_TIMEZONE (default %s %s).",
                DEFAULT_POLL_TIMES,
                DEFAULT_POLL_TIMEZONE,
            )

        schedule = PollSchedule.parse(
            os.getenv('F13F_POLL_TIMES') or DEFAULT_POLL_TIMES,
            os.getenv('F13F_POLL_TIMEZONE') or DEFAULT_POLL_TIMEZONE,
        )

        return cls(
            telegram_bot_token=bot_token,
            telegram_chat_id=chat_id,
            sec_user_agent=user_agent or 'YourName yourname@email.com',
            poll_times=schedule.label(),
            poll_timezone=schedule.timezone_name,
            poll_grace_minutes=_env_int('F13F_POLL_GRACE_MINUTES', 45),
            liveness_interval_seconds=_env_int('F13F_LIVENESS_INTERVAL_SECONDS', 300),
            auto_launch_viewer=_env_bool('F13F_AUTO_LAUNCH_VIEWER', True),
            enable_filtered_daily_summary=_env_bool('F13F_ENABLE_FILTERED_DAILY_SUMMARY', False),
            submissions_recent_limit=_env_int('F13F_SUBMISSIONS_RECENT_LIMIT', 10),
            submissions_request_delay_seconds=_env_float('F13F_SUBMISSIONS_REQUEST_DELAY_SECONDS', 1.0),
            enable_atom_fallback=_env_bool('F13F_ENABLE_ATOM_FALLBACK', True),
            dashboard_base_url=(
                os.getenv('F13F_DASHBOARD_BASE_URL') or 'http://127.0.0.1:5173'
            ).rstrip('/'),
            enable_digest=_env_bool('F13F_ENABLE_DIGEST', True),
            digest_days_before=_env_int('F13F_DIGEST_DAYS_BEFORE', 2),
            digest_days_after=_env_int('F13F_DIGEST_DAYS_AFTER', 7),
            digest_min_age_minutes=_env_int('F13F_DIGEST_MIN_AGE_MINUTES', 45),
            digest_max_pending=_env_int('F13F_DIGEST_MAX_PENDING', 20),
            enable_heartbeat=_env_bool('F13F_ENABLE_HEARTBEAT', True),
            heartbeat_hour=_env_int('F13F_HEARTBEAT_HOUR', 8),
            health_stale_minutes=_env_int('F13F_HEALTH_STALE_MINUTES', 30),
            reminder_days_before=_env_int('F13F_REMINDER_DAYS_BEFORE', 3),
            wave_progress_every_hours=_env_int('F13F_WAVE_PROGRESS_EVERY_HOURS', 6),
            hedge_funds_cik=hedge_funds
        )

    @property
    def telegram_url(self) -> str:
        """Get Telegram API URL"""
        return f'https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage'

    # The template ships YOUR_BOT_TOKEN_HERE / YOUR_CHAT_ID_HERE, which the
    # previous equality check against YOUR_BOT_TOKEN / YOUR_CHAT_ID never
    # matched: a copied-but-unedited config_secret.py validated clean and only
    # failed later, at the first Telegram call.
    PLACEHOLDER_CREDENTIALS = frozenset({
        'YOUR_BOT_TOKEN', 'YOUR_BOT_TOKEN_HERE',
        'YOUR_CHAT_ID', 'YOUR_CHAT_ID_HERE',
    })

    def validate(self) -> None:
        """Validate configuration"""
        if (self.telegram_bot_token in self.PLACEHOLDER_CREDENTIALS
                or self.telegram_chat_id in self.PLACEHOLDER_CREDENTIALS):
            raise ValueError("ERRORE: Configura BOT_TOKEN e CHAT_ID!")

        if self.sec_user_agent == 'YourName yourname@email.com':
            raise ValueError("WARNING: Configura USER_AGENT con il tuo email!")

        # Fail at startup rather than polling on a zone or cadence the operator
        # did not mean. The same check runs in the reporter.
        self.poll_schedule()
        if self.poll_grace_minutes < 0:
            raise ValueError("F13F_POLL_GRACE_MINUTES non può essere negativo")
        if self.liveness_interval_seconds <= 0:
            raise ValueError("F13F_LIVENESS_INTERVAL_SECONDS deve essere positivo")
        stale_seconds = self.health_stale_minutes * 60
        if stale_seconds <= 0 or self.liveness_interval_seconds >= stale_seconds:
            raise ValueError(
                "F13F_LIVENESS_INTERVAL_SECONDS deve essere minore di "
                "F13F_HEALTH_STALE_MINUTES * 60, altrimenti l'attesa tra una "
                "corsa e l'altra sembra un poller morto"
            )

    def poll_schedule(self) -> PollSchedule:
        """The parsed New York (or overridden) run times."""
        return PollSchedule.parse(self.poll_times, self.poll_timezone)
