"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { BotConfig, BotMetrics, Candle, Direction, IndicatorSeries, Subplot, Trade } from "@/lib/types";
import { computeIndicators, EMPTY_INDICATORS } from "@/lib/indicators";
import { atrRiskLevels, calcCompositeScore, calcFibonacciContext, decideAction } from "@/lib/strategy";
import { INITIAL_STATS } from "@/lib/execution";
import { parseKlineWs, wsUrl } from "@/lib/binance";
import {
  ACCOUNT_POLL_MS,
  DEFAULT_CONFIG,
  FEE_RATE_FUTURES,
  KLINES_LIMIT,
  MAX_CANDLES,
  MIN_CANDLES,
  RECONNECT_DELAY_MS,
} from "@/lib/constants";

function makeInitialMetrics(): BotMetrics {
  return {
    connectionStatus: "idle",
    cooldown: 0,
    lastPrice: null,
    lastScore: 0,
    isPaused: false,
    direction: "none",
    cash: 0,
    availableBalance: 0,
    unrealizedPnl: 0,
    liquidationPrice: null,
    assetQty: 0,
    entryPrice: null,
    marginUsed: 0,
    stopLoss: null,
    takeProfit: null,
    peakEquity: 0,
    trades: [],
    stats: { ...INITIAL_STATS },
    rsi: null,
    macdHist: null,
    atr: null,
    errorMessage: null,
  };
}

interface AccountSnapshot {
  balance: number;
  availableBalance: number;
  position: {
    symbol: string;
    positionAmt: number;
    entryPrice: number;
    markPrice: number;
    unrealizedPnl: number;
    liquidationPrice: number;
    leverage: number;
  } | null;
}

function updateStatsOnClose(
  stats: BotMetrics["stats"],
  pnl: number,
  equity: number,
  startingCash: number
): BotMetrics["stats"] {
  const wins = stats.wins + (pnl > 0 ? 1 : 0);
  const losses = stats.losses + (pnl <= 0 ? 1 : 0);
  const totalTrades = stats.totalTrades + 1;
  const grossProfit = stats.grossProfit + (pnl > 0 ? pnl : 0);
  const grossLoss = stats.grossLoss + (pnl <= 0 ? Math.abs(pnl) : 0);
  return {
    totalTrades,
    wins,
    losses,
    grossProfit,
    grossLoss,
    maxDrawdown: stats.maxDrawdown,
    winRate: totalTrades > 0 ? (wins / totalTrades) * 100 : 0,
    profitFactor: grossLoss > 0 ? grossProfit / grossLoss : grossProfit > 0 ? 999 : 0,
    avgWin: wins > 0 ? grossProfit / wins : 0,
    avgLoss: losses > 0 ? grossLoss / losses : 0,
    totalReturn: startingCash > 0 ? ((equity - startingCash) / startingCash) * 100 : 0,
  };
}

export function useTradingBot() {
  const [config, setConfigState] = useState<BotConfig>({ ...DEFAULT_CONFIG });
  const [metrics, setMetrics] = useState<BotMetrics>(() => makeInitialMetrics());
  const [candles, setCandles] = useState<Candle[]>([]);
  const [indicators, setIndicators] = useState<IndicatorSeries>(EMPTY_INDICATORS);
  const [subplot, setSubplot] = useState<Subplot>("rsi");

  const configRef = useRef<BotConfig>({ ...DEFAULT_CONFIG });
  const candlesRef = useRef<Candle[]>([]);
  const tradeIdRef = useRef(0);
  const socketRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const accountTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const restartIdRef = useRef(0);
  const inFlightOrderRef = useRef(false);
  const startingEquityRef = useRef<number | null>(null);
  const prevDirectionRef = useRef<Direction>("none");
  const prevEntryRef = useRef<number | null>(null);
  const prevQtyRef = useRef<number>(0);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const lastSavedTradeIdRef = useRef(-1);

  const createSession = useCallback(async (cfg: BotConfig): Promise<string | null> => {
    try {
      const res = await fetch("/api/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: cfg.symbol,
          interval: cfg.interval,
          mode: cfg.mode,
          leverage: cfg.leverage,
          tradeSizeUsdt: cfg.tradeSizeUsdt,
          startingCash: cfg.startingCash,
        }),
      });
      if (!res.ok) return null;
      const data = (await res.json()) as { id: string | null };
      return data.id;
    } catch {
      return null;
    }
  }, []);

  const saveTrade = useCallback(async (sid: string, trade: Trade) => {
    try {
      await fetch("/api/trades", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          sessionId: sid,
          tradeId: trade.id,
          side: trade.side,
          price: trade.price,
          qty: trade.qty,
          pnl: trade.pnl,
          reason: trade.reason,
          candleTime: trade.candleTime,
        }),
      });
    } catch {
      /* swallow */
    }
  }, []);

  const updateCandles = useCallback((newCandles: Candle[]): IndicatorSeries => {
    candlesRef.current = newCandles;
    const ind = computeIndicators(newCandles);
    setCandles([...newCandles]);
    setIndicators(ind);
    return ind;
  }, []);

  const loadHistory = useCallback(async (restartId: number) => {
    setMetrics((prev) => ({ ...prev, connectionStatus: "loading" }));
    try {
      const { symbol, interval } = configRef.current;
      const res = await fetch(
        `/api/klines?symbol=${symbol}&interval=${interval}&limit=${KLINES_LIMIT}`
      );
      if (!res.ok) throw new Error("Fetch failed");
      const data: Candle[] = await res.json();
      if (restartId !== restartIdRef.current) return;
      updateCandles(data);
    } catch (e) {
      console.error("History fetch error:", e);
    }
  }, [updateCandles]);

  /** Fetch wallet balance + position, reconcile with local state. */
  const pollAccount = useCallback(async () => {
    const sym = configRef.current.symbol;
    try {
      const res = await fetch(`/api/account?symbol=${sym}`, { cache: "no-store" });
      if (!res.ok) return;
      const data = (await res.json()) as AccountSnapshot;

      setMetrics((prev) => {
        const pos = data.position;
        const positionAmt = pos?.positionAmt ?? 0;
        const direction: Direction =
          positionAmt > 0 ? "long" : positionAmt < 0 ? "short" : "none";
        const entryPrice = direction !== "none" ? pos!.entryPrice : null;
        const unrealizedPnl = pos?.unrealizedPnl ?? 0;
        const liquidationPrice = pos?.liquidationPrice && pos.liquidationPrice > 0 ? pos.liquidationPrice : null;
        const leverage = pos?.leverage ?? configRef.current.leverage;
        const marginUsed = direction !== "none" && entryPrice
          ? (Math.abs(positionAmt) * entryPrice) / leverage
          : 0;

        const equity = data.balance + unrealizedPnl;
        if (startingEquityRef.current == null && data.balance > 0) {
          startingEquityRef.current = equity;
        }
        const startingEquity = startingEquityRef.current ?? equity;
        const peakEquity = Math.max(prev.peakEquity, equity);
        const drawdown = peakEquity > 0 ? ((peakEquity - equity) / peakEquity) * 100 : 0;
        const maxDrawdown = Math.max(prev.stats.maxDrawdown, drawdown);
        const totalReturn = startingEquity > 0 ? ((equity - startingEquity) / startingEquity) * 100 : 0;

        // Detect Binance-side stop-out: had position, now flat
        let trades = prev.trades;
        let stats = { ...prev.stats, maxDrawdown, totalReturn };
        let cooldown = prev.cooldown;
        if (
          prevDirectionRef.current !== "none" &&
          direction === "none" &&
          prevEntryRef.current != null &&
          prev.lastPrice != null
        ) {
          // Synthetic close-trade: we never saw the fill, infer from current mark
          const exitPrice = prev.lastPrice;
          const qty = prevQtyRef.current;
          const sign = prevDirectionRef.current === "long" ? 1 : -1;
          const grossPnl = (exitPrice - prevEntryRef.current) * qty * sign;
          const fees = exitPrice * qty * FEE_RATE_FUTURES * 2;
          const pnl = grossPnl - fees;
          const t: Trade = {
            id: tradeIdRef.current++,
            side: prevDirectionRef.current === "long" ? "SELL" : "COVER",
            price: exitPrice,
            qty,
            pnl,
            reason: "Stop/TP filled on Binance",
            time: new Date().toLocaleTimeString(),
            candleTime: Math.floor(Date.now() / 1000),
          };
          trades = [...trades, t];
          stats = updateStatsOnClose(stats, pnl, equity, startingEquity);
          cooldown = 1;
        }

        prevDirectionRef.current = direction;
        prevEntryRef.current = entryPrice;
        prevQtyRef.current = Math.abs(positionAmt);

        return {
          ...prev,
          cash: data.balance,
          availableBalance: data.availableBalance,
          unrealizedPnl,
          liquidationPrice,
          direction,
          assetQty: positionAmt,
          entryPrice,
          marginUsed,
          peakEquity,
          stats,
          trades,
          cooldown,
          // If Binance flattened us, clear our recorded SL/TP
          stopLoss: direction === "none" ? null : prev.stopLoss,
          takeProfit: direction === "none" ? null : prev.takeProfit,
        };
      });
    } catch {
      /* swallow */
    }
  }, []);

  /** Open a real testnet position. */
  const openPosition = useCallback(
    async (
      direction: "long" | "short",
      reason: string,
      atrNow: number,
      lastClose: number
    ) => {
      if (inFlightOrderRef.current) return;
      inFlightOrderRef.current = true;
      try {
        const { stopLoss, takeProfit } = atrRiskLevels(lastClose, atrNow, direction);
        const res = await fetch("/api/order", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            symbol: configRef.current.symbol,
            side: direction === "long" ? "BUY" : "SELL",
            tradeSizeUsdt: configRef.current.tradeSizeUsdt,
            leverage: configRef.current.leverage,
            stopLoss,
            takeProfit,
          }),
        });
        const data = await res.json();
        if (!res.ok) {
          setMetrics((p) => ({ ...p, errorMessage: data?.error ?? "Order failed" }));
          return;
        }
        const trade: Trade = {
          id: tradeIdRef.current++,
          side: direction === "long" ? "LONG" : "SHORT",
          price: data.fillPrice,
          qty: data.qty,
          pnl: null,
          reason,
          time: new Date().toLocaleTimeString(),
          candleTime: Math.floor(Date.now() / 1000),
        };
        setMetrics((p) => ({
          ...p,
          direction,
          entryPrice: data.fillPrice,
          assetQty: direction === "long" ? data.qty : -data.qty,
          stopLoss: data.stopLoss,
          takeProfit: data.takeProfit,
          trades: [...p.trades, trade],
          errorMessage: null,
        }));
        prevDirectionRef.current = direction;
        prevEntryRef.current = data.fillPrice;
        prevQtyRef.current = data.qty;
        void pollAccount();
      } catch (e) {
        setMetrics((p) => ({ ...p, errorMessage: e instanceof Error ? e.message : "Order error" }));
      } finally {
        inFlightOrderRef.current = false;
      }
    },
    [pollAccount]
  );

  /** Close current real testnet position (strategy-driven). */
  const closePosition = useCallback(async (reason: string) => {
    if (inFlightOrderRef.current) return;
    inFlightOrderRef.current = true;
    try {
      const prevEntry = prevEntryRef.current;
      const prevDir = prevDirectionRef.current;
      const prevQty = prevQtyRef.current;
      const res = await fetch("/api/close", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbol: configRef.current.symbol }),
      });
      const data = await res.json();
      if (!res.ok) {
        setMetrics((p) => ({ ...p, errorMessage: data?.error ?? "Close failed" }));
        return;
      }
      if (data.closed && prevEntry != null && prevDir !== "none") {
        const fillPrice = data.fillPrice ?? prevEntry;
        const qty = data.qty ?? prevQty;
        const sign = prevDir === "long" ? 1 : -1;
        const grossPnl = (fillPrice - prevEntry) * qty * sign;
        const fees = fillPrice * qty * FEE_RATE_FUTURES * 2;
        const pnl = grossPnl - fees;
        const trade: Trade = {
          id: tradeIdRef.current++,
          side: prevDir === "long" ? "SELL" : "COVER",
          price: fillPrice,
          qty,
          pnl,
          reason,
          time: new Date().toLocaleTimeString(),
          candleTime: Math.floor(Date.now() / 1000),
        };
        setMetrics((p) => {
          const equity = p.cash + p.unrealizedPnl;
          const startingEquity = startingEquityRef.current ?? equity;
          return {
            ...p,
            trades: [...p.trades, trade],
            stats: updateStatsOnClose(p.stats, pnl, equity, startingEquity),
            cooldown: 1,
            errorMessage: null,
          };
        });
      }
      void pollAccount();
    } catch (e) {
      setMetrics((p) => ({ ...p, errorMessage: e instanceof Error ? e.message : "Close error" }));
    } finally {
      inFlightOrderRef.current = false;
    }
  }, [pollAccount]);

  const handleMessage = useCallback((event: MessageEvent) => {
    const { candle, closed } = parseKlineWs(JSON.parse(event.data as string));

    const current = candlesRef.current;
    let newCandles: Candle[];
    if (current.length > 0 && current[current.length - 1].time === candle.time) {
      newCandles = [...current.slice(0, -1), candle];
    } else {
      newCandles = [...current, candle];
      if (newCandles.length > MAX_CANDLES) newCandles = newCandles.slice(-MAX_CANDLES);
    }

    const ind = updateCandles(newCandles);
    const n = newCandles.length - 1;
    const rsi = ind.rsi14[n] ?? null;
    const macdHist = ind.macdHist[n] ?? null;
    const atr = ind.atr14[n] ?? null;
    const score = newCandles.length >= MIN_CANDLES ? calcCompositeScore(newCandles, ind) : 0;

    setMetrics((prev) => ({
      ...prev,
      lastPrice: candle.close,
      rsi,
      macdHist,
      atr,
      lastScore: score,
    }));

    // Strategy decision only on closed candle, and not in-flight
    if (!closed || inFlightOrderRef.current) return;

    setMetrics((prev) => {
      if (prev.isPaused) return prev;
      if (prev.cooldown > 0) return { ...prev, cooldown: prev.cooldown - 1 };

      const action = decideAction(score, prev.direction, "futures", prev.cooldown);
      const atrNow = ind.atr14[ind.atr14.length - 1];
      if (action.type === "open" && atrNow != null) {
        const fib = calcFibonacciContext(newCandles, action.direction);
        if (!fib.ok) {
          return {
            ...prev,
            errorMessage: `Fibonacci vetoed ${action.direction.toUpperCase()}: ${fib.reason}`,
          };
        }
        const fibLabel = fib.golden ? "Fib golden" : fib.reclaim ? "Fib reclaim" : "Fib zone";
        const fibPct = fib.retrace == null ? "" : ` ${Math.round(fib.retrace * 1000) / 10}%`;
        void openPosition(action.direction, `${action.reason} · ${fibLabel}${fibPct}`, atrNow, candle.close);
      } else if (action.type === "close" && prev.direction !== "none") {
        void closePosition(action.reason);
      }
      return prev;
    });
  }, [updateCandles, openPosition, closePosition]);

  const connect = useCallback(() => {
    if (socketRef.current) {
      socketRef.current.onclose = null;
      socketRef.current.close();
    }
    if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);

    const { symbol, interval } = configRef.current;
    const ws = new WebSocket(wsUrl(symbol, interval));
    socketRef.current = ws;

    ws.addEventListener("open", () => {
      setMetrics((prev) => ({ ...prev, connectionStatus: "live" }));
    });
    ws.addEventListener("message", handleMessage);
    ws.addEventListener("close", () => {
      setMetrics((prev) => ({
        ...prev,
        connectionStatus: prev.connectionStatus === "live" ? "idle" : prev.connectionStatus,
      }));
      reconnectTimerRef.current = setTimeout(() => {
        if (socketRef.current === ws) connect();
      }, RECONNECT_DELAY_MS);
    });
    ws.addEventListener("error", () => {
      setMetrics((prev) => ({ ...prev, connectionStatus: "error" }));
    });
  }, [handleMessage]);

  const startAccountPolling = useCallback(() => {
    if (accountTimerRef.current) clearInterval(accountTimerRef.current);
    void pollAccount();
    accountTimerRef.current = setInterval(() => {
      void pollAccount();
    }, ACCOUNT_POLL_MS);
  }, [pollAccount]);

  const restart = useCallback(
    (newConfig?: Partial<BotConfig>) => {
      if (newConfig) {
        const merged = { ...configRef.current, ...newConfig, mode: "futures" as const };
        configRef.current = merged;
        setConfigState(merged);
      }
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      if (accountTimerRef.current) clearInterval(accountTimerRef.current);
      const id = ++restartIdRef.current;
      candlesRef.current = [];
      tradeIdRef.current = 0;
      startingEquityRef.current = null;
      prevDirectionRef.current = "none";
      prevEntryRef.current = null;
      prevQtyRef.current = 0;
      setSessionId(null);
      lastSavedTradeIdRef.current = -1;
      setCandles([]);
      setIndicators(EMPTY_INDICATORS);
      setMetrics(makeInitialMetrics());

      // Push leverage to testnet (best-effort)
      void fetch("/api/leverage", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          symbol: configRef.current.symbol,
          leverage: configRef.current.leverage,
        }),
      }).catch(() => {});

      createSession(configRef.current).then((sid) => {
        if (restartIdRef.current === id) setSessionId(sid);
      });

      loadHistory(id).then(() => {
        if (restartIdRef.current === id) {
          connect();
          startAccountPolling();
        }
      });
    },
    [loadHistory, connect, createSession, startAccountPolling]
  );

  // Persist new trades
  useEffect(() => {
    if (!sessionId) return;
    const lastSaved = lastSavedTradeIdRef.current;
    const newOnes = metrics.trades.filter((t) => t.id > lastSaved);
    if (newOnes.length === 0) return;
    lastSavedTradeIdRef.current = newOnes[newOnes.length - 1].id;
    newOnes.forEach((t) => {
      void saveTrade(sessionId, t);
    });
  }, [metrics.trades, sessionId, saveTrade]);

  useEffect(() => {
    restart();
    return () => {
      restartIdRef.current = -1;
      if (socketRef.current) {
        socketRef.current.onclose = null;
        socketRef.current.close();
      }
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
      if (accountTimerRef.current) clearInterval(accountTimerRef.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const togglePause = useCallback(() => {
    setMetrics((prev) => ({ ...prev, isPaused: !prev.isPaused }));
  }, []);

  const setConfig = useCallback(
    (updates: Partial<BotConfig>) => {
      restart(updates);
    },
    [restart]
  );

  return { config, setConfig, metrics, candles, indicators, subplot, setSubplot, togglePause, restart };
}
