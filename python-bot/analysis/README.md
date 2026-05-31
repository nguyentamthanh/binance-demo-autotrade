# Analysis — Backtest & Parameter Optimization

Tìm cấu hình `(symbol, interval, threshold, sl_mult, tp_mult)` cho hiệu suất cao nhất bằng cách backtest trên 6 tháng dữ liệu Binance Futures (mainnet public).

## Pipeline

```
fetch_history.py  →  data/*.csv  →  engine.compute_features  →  engine.run_backtest  →  optimize.py → output/results.csv + top3_equity.png
```

## Chạy

```bash
cd python-bot

# 1) Kéo 6 tháng klines cho BTC + ETH × (1m, 5m, 15m, 1h)
python -m analysis.fetch_history --months 6

# 2) Grid search 320 combo/symbol và xuất report
python -m analysis.optimize
```

Output:
- `analysis/output/results.csv` — toàn bộ 640 backtest, sort theo Sharpe.
- `analysis/output/best_per_pair.csv` — best 1 combo cho mỗi (symbol, interval).
- `analysis/output/top3_equity.png` — equity curve của top-3 toàn bộ.

## Tham số đang scan

| Param | Giá trị |
|---|---|
| `score_threshold` | 30, 40, 50, 60, 70 |
| `atr_sl_mult` | 1.0, 1.5, 2.0, 2.5 |
| `atr_tp_mult` | 2.0, 3.0, 4.0, 5.0 |
| Cố định | fee 0.04% taker, slippage 2bps/5bps, leverage 5x, trade size 200 USDT, starting 10k USDT |

## Áp dụng kết quả vào bot live

Sau khi tìm được combo tốt nhất (vd thr=60, sl=2.0, tp=4.0 cho ETHUSDT 15m), sửa:

- `python-bot/.env`:
  ```
  SYMBOL=ethusdt
  INTERVAL=15m
  ```
- `python-bot/strategy.py`:
  ```python
  SCORE_THRESHOLD = 60
  ATR_SL_MULT = 2.0
  ATR_TP_MULT = 4.0
  ```

Rồi restart bot — chiến lược mới đã được tối ưu trên 6 tháng quá khứ.

## Lưu ý đọc kết quả

- **Sharpe > 1.5** là tốt cho strategy intraday, > 2 rất tốt — nhưng cần ≥ 50 trades để có ý nghĩa thống kê.
- **Max drawdown < 15%** là chấp nhận được. >30% rủi ro tâm lý cao.
- **Profit Factor > 1.5** (gross profit / gross loss) → strategy có edge thực.
- **Win rate** thấp (30-40%) không xấu nếu PF cao — trend-following thường vậy.
- **Số trade thấp** (<10) → kết quả không tin cậy, có thể overfit.

## Tránh overfit

- Đừng pick combo có metric quá đẹp nhưng chỉ vài lệnh.
- Test trên 2 symbols (BTC + ETH) — chọn combo robust ở cả hai.
- Bước tiếp theo (nâng cao): walk-forward — train trên 3 tháng đầu, validate trên 3 tháng sau, chỉ tin combo nào ổn cả hai cửa sổ.
