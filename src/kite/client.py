from datetime import datetime, time as dt_time, timedelta
from zoneinfo import ZoneInfo
import time
import threading
import logging
from typing import Optional, Callable, List, Dict

try:
    from kiteconnect import KiteConnect
except Exception:  # pragma: no cover
    KiteConnect = None

logger = logging.getLogger(__name__)
logger.addHandler(logging.NullHandler())


class KiteClient:
    def __init__(self, api_key, access_token):
        self.api_key = api_key
        self.access_token = access_token
        self.base_url = "https://api.kite.trade"
        self._kite = None
        self._instruments_cache: Dict[str, int] = {}
        # market times in IST
        self.MARKET_TZ = ZoneInfo("Asia/Kolkata")
        self.MARKET_OPEN = dt_time(9, 15)
        self.MARKET_CLOSE = dt_time(15, 30)

    def _create_kite_session(self):
        if KiteConnect is None:
            raise RuntimeError("kiteconnect library is required. Install with: pip install kiteconnect")
        kite = KiteConnect(api_key=self.api_key)
        kite.set_access_token(self.access_token)
        return kite

    def authenticate(self):
        # Initialize or refresh KiteConnect session
        if self._kite is None:
            self._kite = self._create_kite_session()
        else:
            # re-set access token in existing session
            try:
                self._kite.set_access_token(self.access_token)
            except Exception:
                # recreate session if set_access_token not available or fails
                self._kite = self._create_kite_session()

    def get_instruments(self, refresh: bool = False) -> List[Dict]:
        """
        Return full instruments list from Kite. Caches are not persisted across runs.
        Set refresh=True to fetch again.
        """
        self.authenticate()
        return self._kite.instruments()

    def get_instrument_token(self, symbol: str) -> Optional[int]:
        """
        Try to find instrument_token for given symbol (e.g. "NIFTY 50" or "NIFTY").
        Caches lookup results in-memory.
        """
        if symbol is None:
            return None
        key = symbol.strip().upper()
        if key in self._instruments_cache:
            return self._instruments_cache[key]

        instruments = self.get_instruments()
        # prefer exact tradingsymbol match
        for inst in instruments:
            if inst.get("tradingsymbol", "").upper() == key:
                token = int(inst["instrument_token"])
                self._instruments_cache[key] = token
                return token

        # fallback: find an instrument containing NIFTY and is NSE index
        for inst in instruments:
            ts = inst.get("tradingsymbol", "").upper()
            exchange = inst.get("exchange", "").upper()
            if "NIFTY" in key:
                if "NIFTY" in ts and exchange in ("NSE", ""):
                    token = int(inst["instrument_token"])
                    self._instruments_cache[key] = token
                    return token

        logger.warning("Instrument token for %s not found", symbol)
        return None

    def place_order(self, order_details):
        # Logic to place an order through Kite API
        self.authenticate()
        return self._kite.place_order(**order_details)

    def get_order_status(self, order_id):
        # Logic to get the status of an order
        self.authenticate()
        return self._kite.order_history(order_id)

    def get_positions(self):
        # Logic to fetch current positions
        self.authenticate()
        return self._kite.positions()

    def get_market_data(self, symbol):
        # Logic to fetch market data for a given symbol
        self.authenticate()
        return self._kite.ltp(symbol)

    def fetch_today_3min_candles(self, symbol: str) -> List[Dict]:
        """
        Fetch 3-minute candles from market open (09:15 IST) until now (or market close if passed).
        Returns list of candle dicts as provided by kite.historical_data.
        """
        self.authenticate()
        token = self.get_instrument_token(symbol)
        if token is None:
            raise ValueError(f"Instrument token for symbol '{symbol}' not found")

        now = datetime.now(tz=self.MARKET_TZ)
        today = now.date()
        market_open_dt = datetime.combine(today, self.MARKET_OPEN, tzinfo=self.MARKET_TZ)
        market_close_dt = datetime.combine(today, self.MARKET_CLOSE, tzinfo=self.MARKET_TZ)

        if now < market_open_dt:
            logger.info("Market not open yet (now=%s open=%s)", now.isoformat(), market_open_dt.isoformat())
            return []

        to_dt = min(now, market_close_dt)
        # kite.historical_data expects naive datetimes or aware depending on library; passing aware is fine
        candles = self._kite.historical_data(instrument_token=token,
                                            from_date=market_open_dt,
                                            to_date=to_dt,
                                            interval="3minute")
        return candles

    def _sleep_until_next_minute(self):
        now = datetime.now(tz=self.MARKET_TZ)
        next_min = (now + timedelta(minutes=1)).replace(second=0, microsecond=0)
        sleep_secs = (next_min - now).total_seconds()
        if sleep_secs > 0:
            time.sleep(sleep_secs)

    def run_minutely_fetch(self, symbol: str, callback: Optional[Callable[[List[Dict]], None]] = None,
                       stop_event: Optional[threading.Event] = None):
        """
        Blocking loop that fetches today's 3-minute candles from market open up to now every whole minute
        and invokes `callback(candles)` with the latest list. If callback is None, results are logged.

        Example:
            stop_evt = threading.Event()
            t = threading.Thread(target=kite_client.run_minutely_fetch, args=("NIFTY 50", my_cb, stop_evt))
            t.start()
            ...
            stop_evt.set()
        """
        if stop_event is None:
            stop_event = threading.Event()

        logger.info("Starting minutely fetch for %s", symbol)
        # first align to the next whole minute boundary so calls happen just after minute ticks
        try:
            while not stop_event.is_set():
                try:
                    candles = self.fetch_today_3min_candles(symbol)
                    if callback:
                        try:
                            callback(candles)
                        except Exception:
                            logger.exception("Callback raised an exception")
                    else:
                        logger.info("Fetched %d 3-min candles for %s", len(candles), symbol)
                except Exception:
                    logger.exception("Error fetching candles")

                # Sleep until next minute boundary, then loop again
                self._sleep_until_next_minute()
        except KeyboardInterrupt:
            logger.info("run_minutely_fetch interrupted by KeyboardInterrupt")
        finally:
            logger.info("run_minutely_fetch stopped for %s", symbol)