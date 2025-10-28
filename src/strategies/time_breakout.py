from datetime import datetime, time as dt_time, timedelta
from zoneinfo import ZoneInfo
import threading
import logging
import time
from typing import List, Dict, Optional

from config.settings import ORDER_QUANTITY  # uses ORDER_QUANTITY defined in settings.py

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


class TimeBreakoutStrategy:
    """
    After the end of 45 minutes from market open (09:15 -> 10:00),
    note the high and low of the last 30 minutes (the 2nd and 3rd 15-min candles).
    When a 3-min candle closes above the high or below the low (trigger candle),
    start polling the LTP every 30 seconds; when the market price crosses the trigger
    candle close in the direction of the trigger, execute a MARKET order immediately.
    A simple 50-point stop-loss (monitoring) is kept in strategy state.
    """

    MARKET_TZ = ZoneInfo("Asia/Kolkata")
    MARKET_OPEN = dt_time(9, 15)
    SL_POINTS = 50  # stop loss after entry (index points)
    PRICE_POLL_INTERVAL = 30.0  # seconds to poll LTP after trigger candle

    def __init__(self, kite_client, symbol: str = "NIFTY_FUTURE_NEAR"):
        self.kite = kite_client
        self.symbol = symbol
        self._lock = threading.Lock()

        # state
        self.levels_set = False
        self.high_level: Optional[float] = None
        self.low_level: Optional[float] = None
        # timestamp (end of 3rd 15-min group) after which trigger candles are valid
        self.levels_set_time: Optional[datetime] = None

        self.trigger_set = False
        self.trigger_side: Optional[str] = None  # 'long' or 'short'
        self.trigger_close: Optional[float] = None
        self.trigger_candle_time: Optional[datetime] = None

        # executed indicates an entry was signalled/taken
        self.executed = False

        # position monitoring + stop loss
        self.position_active = False
        self.entry_price: Optional[float] = None
        self.stop_loss: Optional[float] = None

        # poller for price after trigger
        self._poller_thread: Optional[threading.Thread] = None
        self._poller_stop_event: Optional[threading.Event] = None

        self.stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

        logger.debug("Initialized TimeBreakoutStrategy for symbol=%s", self.symbol)

    def start(self):
        """Start background loop that fetches minutely 3-min candles via KiteClient."""
        logger.debug("Starting strategy thread for %s", self.symbol)
        if self._thread and self._thread.is_alive():
            logger.debug("Strategy thread already running")
            return
        self._thread = threading.Thread(
            target=self.kite.run_minutely_fetch,
            args=(self.symbol, self._on_candles, self.stop_event),
            daemon=True,
        )
        self._thread.start()
        logger.info("TimeBreakoutStrategy started for %s", self.symbol)

    def stop(self):
        logger.debug("Stopping strategy for %s (stop_event set)", self.symbol)
        # stop poller if running
        if self._poller_stop_event:
            logger.debug("Signalling poller to stop")
            self._poller_stop_event.set()
        self.stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
            logger.debug("Main fetch thread joined")
        if self._poller_thread:
            self._poller_thread.join(timeout=5)
            logger.debug("Poller thread joined")
        logger.info("TimeBreakoutStrategy stopped for %s", self.symbol)

    def _get_tradingsymbol_and_exchange(self):
        """Resolve tradingsymbol and exchange from instruments, fallback to provided symbol.
        Returns (tradingsymbol, exchange, qualified_symbol) where qualified_symbol is e.g. "NSE:RELIANCE"
        suitable for passing to get_market_data.
        """
        tradingsymbol = None
        exchange = "NSE"
        try:
            token = self.kite.get_instrument_token(self.symbol)
            logger.debug("_get_tradingsymbol_and_exchange: token=%s for symbol=%s", token, self.symbol)
            if token is not None:
                instruments = self.kite.get_instruments()
                for inst in instruments:
                    try:
                        if int(inst.get("instrument_token", -1)) == int(token):
                            tradingsymbol = inst.get("tradingsymbol")
                            exchange = inst.get("exchange", exchange)
                            logger.debug("Resolved tradingsymbol=%s exchange=%s", tradingsymbol, exchange)
                            break
                    except Exception:
                        continue
        except Exception:
            logger.exception("Error resolving tradingsymbol for %s", self.symbol)

        if not tradingsymbol:
            tradingsymbol = self.symbol
            logger.debug("Falling back to provided symbol as tradingsymbol: %s", tradingsymbol)

        # build qualified symbol used by many market-data endpoints (Exchange:Tradingsymbol)
        try:
            qualified = f"{exchange}:{tradingsymbol}"
        except Exception:
            qualified = tradingsymbol
        return tradingsymbol, exchange, qualified

    def _get_ltp(self, symbol_key: str) -> Optional[float]:
        """Fetch LTP using KiteClient.get_market_data and try to extract numeric last price.
        symbol_key should be the qualified symbol (e.g. 'NSE:RELIANCE') where possible.
        """
        try:
            resp = self.kite.get_market_data(symbol_key)
            logger.debug("_get_ltp resp for %s: %s", symbol_key, repr(resp)[:300])
            if not resp:
                logger.debug("No market data returned for %s", symbol_key)
                return None
            # expected shapes:
            # {"NSE:XXX": {"last_price": 12345.0, ...}}
            if isinstance(resp, dict):
                # direct mapping to symbol_key
                if symbol_key in resp and isinstance(resp[symbol_key], dict):
                    for key in ("last_price", "ltp", "last_trade_price", "lastTradedPrice", "lastPrice"):
                        if key in resp[symbol_key]:
                            logger.debug("Extracted LTP key=%s value=%s", key, resp[symbol_key][key])
                            return float(resp[symbol_key][key])
                # otherwise inspect first nested dict
                for v in resp.values():
                    if isinstance(v, dict):
                        for key in ("last_price", "ltp", "last_trade_price", "lastTradedPrice", "lastPrice"):
                            if key in v:
                                logger.debug("Extracted LTP from nested dict key=%s value=%s", key, v[key])
                                return float(v[key])
                # if response is a single numeric mapping
                vals = [x for x in resp.values() if isinstance(x, (int, float))]
                if vals:
                    logger.debug("Extracted numeric LTP from values: %s", vals[0])
                    return float(vals[0])
            # fallback: if API returned a single numeric
            if isinstance(resp, (int, float)):
                logger.debug("Market data is numeric %s", resp)
                return float(resp)
        except Exception:
            logger.exception("Error fetching LTP for %s", symbol_key)
        return None

    def _poll_for_price_and_place_market_order(self, trigger_close: float, side: str, tradingsymbol: str, exchange: str, qty: int, qualified_symbol: str = None):
        """
        Poll LTP every PRICE_POLL_INTERVAL seconds and execute a MARKET order as soon as LTP
        crosses the trigger_close in the direction of the trigger side.
        """
        if not qualified_symbol:
            qualified_symbol = f"{exchange}:{tradingsymbol}"
        logger.info("Starting price poller for trigger %.2f side=%s (poll interval %.1fs) symbol=%s", trigger_close, side, self.PRICE_POLL_INTERVAL, qualified_symbol)
        stop_evt = threading.Event()
        self._poller_stop_event = stop_evt

        try:
            while not stop_evt.is_set() and not self.stop_event.is_set():
                logger.debug("Poller loop: fetching LTP for %s", qualified_symbol)
                ltp = self._get_ltp(qualified_symbol)
                if ltp is None:
                    logger.debug("LTP not available yet for %s, will retry", qualified_symbol)
                else:
                    logger.debug("Polled LTP=%s for %s", ltp, qualified_symbol)
                    if side == "long":
                        # execute when price >= trigger_close (cross upward)
                        if ltp >= trigger_close:
                            logger.info("Price crossed trigger for LONG: ltp=%.2f >= trigger=%.2f — placing MARKET order", ltp, trigger_close)
                            try:
                                order_details = {
                                    "tradingsymbol": tradingsymbol,
                                    "exchange": exchange,
                                    "transaction_type": "BUY",
                                    "quantity": qty,
                                    "order_type": "MARKET",
                                    "product": "MIS",
                                    "variety": "regular",
                                }
                                logger.debug("Placing market order details: %s", order_details)
                                resp = self.kite.place_order(order_details)
                                logger.info("Market order placed: %s", resp)
                                # derive order_id from response (support dict, str/int or other non-empty response)
                                order_id = None
                                if resp:
                                    if isinstance(resp, dict):
                                        order_id = resp.get("order_id")
                                        if not order_id:
                                            data = resp.get("data") or {}
                                            order_id = data.get("order_id")
                                            if not order_id:
                                                order_obj = data.get("order") or resp.get("order") or {}
                                                order_id = order_obj.get("order_id") or order_obj.get("id")
                                    elif isinstance(resp, (str, int)):
                                        order_id = str(resp)
                                    else:
                                        try:
                                            order_id = str(resp)
                                        except Exception:
                                            order_id = None
                                logger.debug("Market order response derived order_id=%s", order_id)
                                if order_id:
                                    threading.Thread(target=self._watch_order, args=(order_id,), daemon=True).start()
                            except Exception:
                                logger.exception("Failed to place MARKET order for LONG")
                            # mark state and stop poller
                            self.executed = True
                            self.position_active = True
                            self.entry_price = ltp
                            self.stop_loss = self.entry_price - self.SL_POINTS
                            logger.info("Position marked active (market entry). entry=%.2f SL=%.2f", self.entry_price, self.stop_loss)
                            stop_evt.set()
                            return
                    else:
                        # SHORT: execute when price <= trigger_close (cross downward)
                        if ltp <= trigger_close:
                            logger.info("Price crossed trigger for SHORT: ltp=%.2f <= trigger=%.2f — placing MARKET order", ltp, trigger_close)
                            try:
                                order_details = {
                                    "tradingsymbol": tradingsymbol,
                                    "exchange": exchange,
                                    "transaction_type": "SELL",
                                    "quantity": qty,
                                    "order_type": "MARKET",
                                    "product": "MIS",
                                    "variety": "regular",
                                }
                                logger.debug("Placing market order details: %s", order_details)
                                resp = self.kite.place_order(order_details)
                                logger.info("Market order placed: %s", resp)
                                # derive order_id from response (support dict, str/int or other non-empty response)
                                order_id = None
                                if resp:
                                    if isinstance(resp, dict):
                                        order_id = resp.get("order_id")
                                        if not order_id:
                                            data = resp.get("data") or {}
                                            order_id = data.get("order_id")
                                            if not order_id:
                                                order_obj = data.get("order") or resp.get("order") or {}
                                                order_id = order_obj.get("order_id") or order_obj.get("id")
                                    elif isinstance(resp, (str, int)):
                                        order_id = str(resp)
                                    else:
                                        try:
                                            order_id = str(resp)
                                        except Exception:
                                            order_id = None
                                logger.debug("Market order response derived order_id=%s", order_id)
                                if order_id:
                                    threading.Thread(target=self._watch_order, args=(order_id,), daemon=True).start()
                            except Exception:
                                logger.exception("Failed to place MARKET order for SHORT")
                            self.executed = True
                            self.position_active = True
                            self.entry_price = ltp
                            self.stop_loss = self.entry_price + self.SL_POINTS
                            logger.info("Position marked active (market entry). entry=%.2f SL=%.2f", self.entry_price, self.stop_loss)
                            stop_evt.set()
                            return

                # wait before next poll; be responsive to stop_event
                logger.debug("Poller sleeping for %s seconds (in 1s increments for responsiveness)", self.PRICE_POLL_INTERVAL)
                for _ in range(int(self.PRICE_POLL_INTERVAL)):
                    if stop_evt.is_set() or self.stop_event.is_set():
                        logger.debug("Poller stop_event set, breaking sleep loop")
                        break
                    time.sleep(1)
        except Exception:
            logger.exception("Unhandled error in price poller")
        finally:
            logger.info("Price poller stopped for trigger %.2f side=%s", trigger_close, side)
            self._poller_stop_event = None
            self._poller_thread = None

    def _on_candles(self, candles: List[Dict]):
        """
        Callback invoked every minute with 3-min candles from market open until now.
        Each candle expected to have keys: 'date', 'open', 'high', 'low', 'close'
        """
        if not candles:
            logger.debug("_on_candles called with empty candles")
            return

        try:
            with self._lock:
                # Ensure candles are sorted ascending by date
                candles = sorted(candles, key=lambda c: c["date"])

                # Only consider fully-closed 3-min candles.
                # Some data sources may return an in-flight (current) 3-min candle;
                # exclude any candle whose timestamp is within the last 3 minutes.
                now = datetime.now(tz=self.MARKET_TZ)
                closed_cutoff = now - timedelta(minutes=3) - timedelta(seconds=2)  # 2s tolerance
                closed_candles = [c for c in candles if c["date"] <= closed_cutoff]
                if len(closed_candles) < len(candles):
                    logger.debug("Filtered out %d in-flight 3-min candles; using %d closed candles",
                                 len(candles) - len(closed_candles), len(closed_candles))

                # Work with closed_candles for level computation and trigger detection
                candles_to_use = closed_candles

                # If levels not set, attempt to compute once we have at least 15 closed 3-min candles (45 minutes)
                if not self.levels_set and len(candles_to_use) >= 15:
                    # Build 15-min candles by grouping every 5 consecutive closed 3-min candles
                    group_count = len(candles_to_use) // 5
                    if group_count >= 3:
                        # indices: 0 -> 1st 15-min, 1 -> 2nd, 2 -> 3rd
                        def agg(group):
                            return {
                                "high": max(c["high"] for c in group),
                                "low": min(c["low"] for c in group),
                                "start": group[0]["date"],
                                "end": group[-1]["date"],
                            }

                        groups = [agg(candles_to_use[i * 5 : i * 5 + 5]) for i in range(group_count)]
                        second = groups[1]
                        third = groups[2]

                        self.high_level = max(second["high"], third["high"])
                        self.low_level = min(second["low"], third["low"])
                        # record the timestamp of the 3rd 15-min group's end;
                        # only candles strictly after this time should be considered triggers
                        try:
                            self.levels_set_time = third.get("end") or third.get("end_time") or None
                        except Exception:
                            self.levels_set_time = None
                        self.levels_set = True
                        logger.info(
                            "Levels set - HIGH: %.2f LOW: %.2f (from 2nd & 3rd 15-min candles)",
                            self.high_level,
                            self.low_level,
                        )
                        logger.debug("15-min groups second=%s third=%s", second, third)

                # if levels set and no executed entry yet, check for trigger
                if self.levels_set and not self.executed:
                    if not candles_to_use:
                        logger.debug("No closed candles available for trigger check")
                        return
                    # find the first closed 3-min candle AFTER levels_set_time that closes beyond levels
                    for c in candles_to_use:
                        # skip any candle that is not strictly after the groups used to compute levels
                        if self.levels_set_time and c["date"] <= self.levels_set_time:
                            continue
                        # first crossing candle (chronological)
                        if c.get("close") is None:
                            continue
                        if not self.trigger_set and c["close"] > self.high_level:
                            # LONG trigger detected -> start polling LTP and execute market when price crosses
                            self.trigger_set = True
                            self.trigger_side = "long"
                            # use trigger candle HIGH as trigger price (fallback to close if missing)
                            self.trigger_close = float(c.get("high", c.get("close")))
                            self.trigger_candle_time = c["date"]
                            logger.info("Trigger detected LONG at trigger_price(=candle.high)=%.2f on %s (first crossing candle). Starting LTP poller.",
                                        self.trigger_close, self.trigger_candle_time.isoformat())

                            tradingsymbol, exchange, qualified = self._get_tradingsymbol_and_exchange()
                            try:
                                qty = int(ORDER_QUANTITY) if ORDER_QUANTITY else 1
                            except Exception:
                                qty = 1

                            # start poller thread
                            if self._poller_thread is None:
                                logger.debug("Spawning poller thread for LONG trigger (tradingsymbol=%s exchange=%s qty=%s)", tradingsymbol, exchange, qty)
                                self._poller_thread = threading.Thread(
                                    target=self._poll_for_price_and_place_market_order,
                                    args=(self.trigger_close, "long", tradingsymbol, exchange, qty, qualified),
                                    daemon=True,
                                )
                                self._poller_thread.start()

                        elif not self.trigger_set and c["close"] < self.low_level:
                            # SHORT trigger detected -> start polling LTP and execute market when price crosses
                            self.trigger_set = True
                            self.trigger_side = "short"
                            # use trigger candle LOW as trigger price (fallback to close if missing)
                            self.trigger_close = float(c.get("low", c.get("close")))
                            self.trigger_candle_time = c["date"]
                            logger.info("Trigger detected SHORT at trigger_price(=candle.low)=%.2f on %s (first crossing candle). Starting LTP poller.",
                                        self.trigger_close, self.trigger_candle_time.isoformat())

                            tradingsymbol, exchange, qualified = self._get_tradingsymbol_and_exchange()
                            try:
                                qty = int(ORDER_QUANTITY) if ORDER_QUANTITY else 1
                            except Exception:
                                qty = 1

                            if self._poller_thread is None:
                                logger.debug("Spawning poller thread for SHORT trigger (tradingsymbol=%s exchange=%s qty=%s)", tradingsymbol, exchange, qty)
                                self._poller_thread = threading.Thread(
                                    target=self._poll_for_price_and_place_market_order,
                                    args=(self.trigger_close, "short", tradingsymbol, exchange, qty, qualified),
                                    daemon=True,
                                )
                                self._poller_thread.start()
                            # break after first trigger handled
                            break
                    # end for

                # monitor active position for simple stop-loss hit (based on fully-closed 3-min candle extremes)
                if self.position_active:
                    latest_for_monitor = candles_to_use[-1] if candles_to_use else candles[-1]
                    t = latest_for_monitor["date"]
                    logger.debug("Monitoring active position: entry=%s SL=%s candle_high=%s candle_low=%s", self.entry_price, self.stop_loss, latest_for_monitor.get("high"), latest_for_monitor.get("low"))
                    if self.entry_price is None or self.stop_loss is None:
                        return

                    if self.trigger_side == "long":
                        if latest_for_monitor.get("low", 0) <= self.stop_loss:
                            logger.info(
                                "STOP LOSS HIT LONG: entry=%.2f SL=%.2f candle_low=%.2f at %s — closing local position state",
                                self.entry_price,
                                self.stop_loss,
                                latest_for_monitor.get("low"),
                                t.isoformat(),
                            )
                            self._reset_after_trade()
                    elif self.trigger_side == "short":
                        if latest_for_monitor.get("high", 0) >= self.stop_loss:
                            logger.info(
                                "STOP LOSS HIT SHORT: entry=%.2f SL=%.2f candle_high=%.2f at %s — closing local position state",
                                self.entry_price,
                                self.stop_loss,
                                latest_for_monitor.get("high"),
                                t.isoformat(),
                            )
                            self._reset_after_trade()
        except Exception:
            logger.exception("Error in TimeBreakoutStrategy _on_candles")

    def _watch_order(self, order_id: str, poll_interval: float = 3.0):
        """
        Poll order status until it reaches a terminal state and log updates.
        Notifies on execution/fill or rejection and updates local state.
        """
        try:
            logger.info("Starting order watcher for order_id=%s", order_id)
            terminal_non_filled = {"rejected", "cancelled", "rejected_by_broker", "cancelled_by_user"}
            seen_states = set()
            while True:
                logger.debug("Polling order status for %s", order_id)
                try:
                    status_resp = self.kite.get_order_status(order_id)
                    logger.debug("Order status response: %s", repr(status_resp)[:300])
                except Exception:
                    logger.exception("Error fetching order status for %s", order_id)
                    time.sleep(poll_interval)
                    continue

                status = None
                avg_price = None
                try:
                    if isinstance(status_resp, dict):
                        status = status_resp.get("status") or status_resp.get("data", {}).get("status")
                        avg_price = status_resp.get("average_price") or status_resp.get("data", {}).get("average_price")
                        if not status:
                            order_obj = status_resp.get("data") or status_resp.get("order") or status_resp.get("data", {}).get("order")
                            if isinstance(order_obj, dict):
                                status = status or order_obj.get("status")
                                avg_price = avg_price or order_obj.get("average_price") or order_obj.get("filled_avg_price")
                except Exception:
                    logger.exception("Error normalizing order status for %s", order_id)

                s_lower = str(status).strip().lower() if status else None

                if s_lower and s_lower not in seen_states:
                    logger.info("Order %s status update: %s (avg_price=%s)", order_id, status, avg_price)
                    seen_states.add(s_lower)

                if s_lower in ("complete", "filled", "fully filled"):
                    try:
                        if avg_price:
                            self.entry_price = float(avg_price)
                        logger.info("Order %s executed/filled at avg_price=%s", order_id, avg_price)
                    except Exception:
                        logger.exception("Error updating entry price after fill")
                    return

                if s_lower in terminal_non_filled:
                    logger.info("Order %s ended in terminal state: %s — resetting local state", order_id, status)
                    self._reset_after_trade()
                    return

                time.sleep(poll_interval)
        except Exception:
            logger.exception("Unhandled error in order watcher for %s", order_id)

    def _reset_after_trade(self):
        """
        Reset trigger/entry state so strategy can look for further setups.
        Note: levels_set is retained for the day.
        """
        # stop price poller if running
        if self._poller_stop_event:
            logger.debug("Resetting after trade: stopping poller if active")
            self._poller_stop_event.set()
            self._poller_stop_event = None
        self._poller_thread = None

        logger.debug("Resetting strategy state after trade")
        self.trigger_set = False
        self.trigger_side = None
        self.trigger_close = None
        self.trigger_candle_time = None
        self.executed = False
        self.position_active = False
        self.entry_price = None
        self.stop_loss = None
