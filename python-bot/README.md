# Binance Testnet Bot (Python)

Bot tự động giao dịch trên Binance Futures Testnet. Logic chiến lược giống bản Next.js, viết lại bằng Python.

## Cài đặt

```bash
cd python-bot
python -m venv .venv
.venv\Scripts\activate         # Windows
# source .venv/bin/activate    # macOS/Linux
pip install -r requirements.txt
```

## Cấu hình

`.env` đã có sẵn keys testnet. Có thể đổi:

```
SYMBOL=btcusdt        # btcusdt | ethusdt
INTERVAL=1m           # 1m | 5m | 15m | 1h
LEVERAGE=5
TRADE_SIZE_USDT=200
```

## Chạy

```bash
uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```

Mở http://127.0.0.1:8000 — UI sẽ refresh 2s/lần.

Chi tiết từng lệnh xem trên **https://testnet.binancefuture.com** (đăng nhập bằng tài khoản testnet của bạn).

## Kiến trúc

- `binance_client.py` — REST + signing + symbol filters
- `indicators.py` — EMA / RSI / MACD / Bollinger / ATR (Wilder)
- `strategy.py` — composite score ±100, threshold ±50, ATR SL/TP
- `bot.py` — WS klines + decide + execute (MARKET entry + STOP_MARKET SL + TAKE_PROFIT_MARKET TP)
- `app.py` — FastAPI lifespan, /api/status JSON
- `index.html` — single-page poll UI

## Strategy

Trên mỗi candle đóng:
1. Compute composite score (EMA trend, RSI zone, MACD hist momentum, BB position) — mỗi cấu phần ±25.
2. Nếu `PRECISION_MODE=1`, bot chỉ vào lệnh khi tín hiệu còn khớp precision gate theo symbol/interval.
3. Với profile 5m hiện tại, bot ưu tiên long-only setup đã mine từ lịch sử: BTC dùng BB position + MACD histogram + UTC hour; ETH dùng MACD histogram + EMA55 distance + UTC hour.
4. Nếu đang long mà score < 0 hoặc đang short mà score > 0 → MARKET close.
5. SL/TP được tính bằng ATR. Testnet có thể reject stop orders, nên bot theo dõi local mark price và đóng MARKET reduce-only khi chạm SL/TP.

Sync vị thế qua `/fapi/v2/positionRisk` mỗi 3s — phát hiện stop-out từ Binance, log vào event feed.
