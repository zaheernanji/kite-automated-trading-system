from datetime import datetime, time as dt_time, timedelta
from zoneinfo import ZoneInfo
import threading
import logging
from typing import List, Dict, Optional

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


class TimeBreakoutStrategy:
    """
    After the end of 45 minutes from market open (09:15 -> 10:00),
    note the high and low of the last 30 minutes (the 2nd and 3rd 15-min candles).
    When a 3-min candle closes above the high or below the low (trigger candle),
    and the subsequent 3-min candle crosses the trigger candle's close price,
    log that a trade is being taken.
    """

    MARKET_TZ = ZoneInfo("Asia/Kolkata")
    MARKET_OPEN = dt_time(9, 15)

    def __init__(self, kite_client, symbol: str = "NIFTY 50"):
        self.kite = kite_client
        self.symbol = symbol
        self._lock = threading.Lock()

        # state
        self.levels_set = False
        self.high_level: Optional[float] = None
        self.low_level: Optional[float] = None

        self.trigger_set = False
        self.trigger_side: Optional[str] = None  # 'long' or 'short'
        self.trigger_close: Optional[float] = None
        self.trigger_candle_time: Optional[datetime] = None

        # executed indicates an entry was signalled/taken
        self.executed = False

        # position monitoring + stop loss (added)
        self.position_active = False
        self.entry_price: Optional[float] = None
        self.stop_loss: Optional[float] = None
        self.SL_POINTS = 50  # stop loss in index points

        self.stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self):
        """Start the minutely fetch loop (runs in a background thread)."""
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(
            target=self.kite.run_minutely_fetch,
            args=(self.symbol, self._on_candles, self.stop_event),
            daemon=True,
        )
        self._thread.start()
        logger.info("TimeBreakoutStrategy started for %s", self.symbol)

    def stop(self):
        self.stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("TimeBreakoutStrategy stopped for %s", self.symbol)

    def _on_candles(self, candles: List[Dict]):
        """
        Callback invoked every minute with 3-min candles from market open until now.
        Expects each candle to have keys: 'date', 'open', 'high', 'low', 'close', ...
        """
        if not candles:
            return

        try:
            with self._lock:
                # Ensure candles are sorted ascending by date
                candles = sorted(candles, key=lambda c: c["date"])

                # If levels not set, attempt to compute once we have at least 15 3-min candles (45 minutes)
                if not self.levels_set and len(candles) >= 15:
                    # Build 15-min candles by grouping every 5 consecutive 3-min candles
                    group_count = len(candles) // 5
                    if group_count >= 3:
                        # indices: 0 -> 1st 15-min, 1 -> 2nd, 2 -> 3rd
                        def agg(group):
                            return {
                                "high": max(c["high"] for c in group),
                                "low": min(c["low"] for c in group),
                                "start": group[0]["date"],
                                "end": group[-1]["date"],
                            }

                        groups = [agg(candles[i * 5 : i * 5 + 5]) for i in range(group_count)]
                        second = groups[1]
                        third = groups[2]

                        self.high_level = max(second["high"], third["high"])
                        self.low_level = min(second["low"], third["low"])
                        self.levels_set = True
                        logger.info(
                            "Levels set at %s - HIGH: %.2f LOW: %.2f (derived from 2nd and 3rd 15-min candles)",
                            datetime.now(tz=self.MARKET_TZ).isoformat(),
                            self.high_level,
                            self.low_level,
                        )

                # If levels are set and we haven't executed a trade yet, check for triggers
                if self.levels_set and not self.executed:
                    latest = candles[-1]  # most recent closed 3-min candle
                    latest_time = latest["date"]

                    # If trigger not set, look for a trigger candle (a 3-min close beyond levels)
                    if not self.trigger_set:
                        if latest["close"] > self.high_level:
                            self.trigger_set = True
                            self.trigger_side = "long"
                            self.trigger_close = float(latest["close"])
                            self.trigger_candle_time = latest_time
                            logger.info(
                                "Trigger detected LONG at %.2f on candle ending %s",
                                self.trigger_close,
                                latest_time.isoformat(),
                            )
                        elif latest["close"] < self.low_level:
                            self.trigger_set = True
                            self.trigger_side = "short"
                            self.trigger_close = float(latest["close"])
                            self.trigger_candle_time = latest_time
                            logger.info(
                                "Trigger detected SHORT at %.2f on candle ending %s",
                                self.trigger_close,
                                latest_time.isoformat(),
                            )

                    # If trigger is set, wait for the next 3-min candle to cross the trigger candle price
                    elif self.trigger_set and not self.executed:
                        # Ensure we are looking at a candle that comes after the trigger candle
                        if latest_time > (self.trigger_candle_time or latest_time):
                            if self.trigger_side == "long":
                                # If the next candle's high crosses trigger_close => take trade
                                if latest.get("high", 0) > self.trigger_close:
                                    # mark trade taken and set SL
                                    self.executed = True
                                    self.position_active = True
                                    self.entry_price = float(self.trigger_close)
                                    self.stop_loss = self.entry_price - self.SL_POINTS
                                    logger.info(
                                        "TAKE TRADE LONG: entry=%.2f trigger_close=%.2f crossed by next candle high=%.2f at %s | SL=%.2f",
                                        self.entry_price,
                                        self.trigger_close,
                                        latest.get("high"),
                                        latest_time.isoformat(),
                                        self.stop_loss,
                                    )
                                else:
                                    # no cross — keep waiting until either cross or some timeout (not implemented)
                                    logger.debug(
                                        "LONG trigger waiting: next candle high=%.2f did not cross trigger_close=%.2f",
                                        latest.get("high"),
                                        self.trigger_close,
                                    )
                            elif self.trigger_side == "short":
                                if latest.get("low", 0) < self.trigger_close:
                                    self.executed = True
                                    self.position_active = True
                                    self.entry_price = float(self.trigger_close)
                                    self.stop_loss = self.entry_price + self.SL_POINTS
                                    logger.info(
                                        "TAKE TRADE SHORT: entry=%.2f trigger_close=%.2f crossed by next candle low=%.2f at %s | SL=%.2f",
                                        self.entry_price,
                                        self.trigger_close,
                                        latest.get("low"),
                                        latest_time.isoformat(),
                                        self.stop_loss,
                                    )
                                else:
                                    logger.debug(
                                        "SHORT trigger waiting: next candle low=%.2f did not cross trigger_close=%.2f",
                                        latest.get("low"),
                                        self.trigger_close,
                                    )

                # If a position is active, monitor for stop loss (50 points) on each incoming candle
                if self.position_active:
                    # use latest candle (already assigned above if executed path was used), else reassign
                    latest_for_monitor = candles[-1]
                    t = latest_for_monitor["date"]
                    if self.trigger_side == "long":
                        # SL hit if candle low <= stop_loss
                        if latest_for_monitor.get("low", 0) <= (self.stop_loss or -float("inf")):
                            logger.info(
                                "STOP LOSS HIT LONG: entry=%.2f SL=%.2f candle_low=%.2f at %s — closing position",
                                self.entry_price,
                                self.stop_loss,
                                latest_for_monitor.get("low"),
                                t.isoformat(),
                            )
                            # reset position state
                            self.position_active = False
                            # allow new triggers after SL
                            self._reset_after_trade()
                    elif self.trigger_side == "short":
                        # SL hit if candle high >= stop_loss
                        if latest_for_monitor.get("high", 0) >= (self.stop_loss or float("inf")):
                            logger.info(
                                "STOP LOSS HIT SHORT: entry=%.2f SL=%.2f candle_high=%.2f at %s — closing position",
                                self.entry_price,
                                self.stop_loss,
                                latest_for_monitor.get("high"),
                                t.isoformat(),
                            )
                            self.position_active = False
                            self._reset_after_trade()
        except Exception:
            logger.exception("Error in TimeBreakoutStrategy _on_candles")

    def _reset_after_trade(self):
        """
        Reset trigger/levels/executed so system can look for the next setup after a trade completes (SL hit).
        Minimal reset to allow reuse without full restart.
        """
        # Keep levels_set True (levels from 2nd/3rd 15-min remain for the day),
        # but clear trigger and executed so further triggers can be detected.
        self.trigger_set = False
        self.trigger_side = None
        self.trigger_close = None
        self.trigger_candle_time = None
        self.executed = False
        self.entry_price = None
        self.stop_loss = None
