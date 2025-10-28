from datetime import datetime, time as dt_time, timedelta
from zoneinfo import ZoneInfo
import time
import threading
import logging
from typing import Optional, Callable, List, Dict, TYPE_CHECKING

# For type checkers import the real type; at runtime we load via importlib to avoid hard import errors.
if TYPE_CHECKING:
    from kiteconnect import KiteConnect  # type: ignore

try:
    import importlib
    _kc = importlib.import_module("kiteconnect")
    KiteConnect = getattr(_kc, "KiteConnect", None)
except Exception:  # pragma: no cover
    KiteConnect = None  # type: ignore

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
        Try to find an instrument token for the provided symbol.
        Symbol search is case-insensitive and tries to match common index naming (e.g. 'NIFTY 50' / 'NIFTY').
        Caches results for reuse.
        """
        key = symbol.strip().upper()
        if key in self._instruments_cache:
            return self._instruments_cache[key]

        instruments = self.get_instruments()
        # prefer exact trading symbol match
        for inst in instruments:
            if inst.get("tradingsymbol", "").upper() == key:
                self._instruments_cache[key] = int(inst["instrument_token"])
                return self._instruments_cache[key]

        # If user asked for nearest NIFTY future token (special keyword), find FUT contracts
        if "NIFTY_FUTURE" in key or "NIFTY FUT" in key or key.startswith("NIFTY"):
            # collect candidate futures whose tradingsymbol contains NIFTY
            futs = []
            from datetime import date
            today = date.today()
            for inst in instruments:
                ts = inst.get("tradingsymbol", "").upper()
                itype = inst.get("instrument_type", "") or inst.get("instrument_type", "")
                exchange = inst.get("exchange", "").upper()
                itype_u = (itype or "").upper()
                if "NIFTY" in ts and ("FUT" in itype_u or "FUTURE" in itype_u):
                    expiry = inst.get("expiry") or inst.get("expiry_date") or ""
                    # try parse expiry if present (YYYY-MM-DD)
                    exp_date = None
                    try:
                        if expiry:
                            from datetime import date as _date
                            exp_date = _date.fromisoformat(expiry)
                    except Exception:
                        exp_date = None
                    futs.append((inst, exp_date))

            # choose nearest expiry >= today, else choose earliest available
            if futs:
                valid = [ (i, e) for (i, e) in futs if e is not None and e >= today ]
                pick = None
                if valid:
                    pick = min(valid, key=lambda ie: ie[1])[0]
                else:
                    # fall back to futures with any expiry (choose earliest non-none)
                    none_expiry = [ (i, e) for (i, e) in futs if e is None ]
                    if none_expiry:
                        pick = none_expiry[0][0]
                    else:
                        pick = min(futs, key=lambda ie: ie[1] or today)[0]

                if pick:
                    token = int(pick["instrument_token"])
                    self._instruments_cache[key] = token
                    return token

        # fallback: look for instruments that contain 'NIFTY' and are in NSE and are index
        for inst in instruments:
            ts = inst.get("tradingsymbol", "").upper()
            exchange = inst.get("exchange", "").upper()
            instrument_type = inst.get("instrument_type", "").upper()
            if "NIFTY" in key:
                if "NIFTY" in ts and exchange in ("NSE", "") and ("INDEX" in instrument_type or "IND" in instrument_type or inst.get("segment","").upper().startswith("NSE")):
                    self._instruments_cache[key] = int(inst["instrument_token"])
                    return self._instruments_cache[key]

        logger.warning("Instrument token for %s not found in instruments dump", symbol)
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
        print(f"Fetched instrument token for {symbol}: {token}")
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