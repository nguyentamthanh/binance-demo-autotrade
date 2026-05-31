"use client";

import { useEffect, useRef } from "react";
import {
  createChart,
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  createSeriesMarkers,
  type IChartApi,
  type ISeriesApi,
  type ISeriesMarkersPluginApi,
  type CandlestickData,
  type LineData,
  type HistogramData,
  type UTCTimestamp,
  type Time,
  ColorType,
  CrosshairMode,
} from "lightweight-charts";
import { Card, CardHeader, CardTitle, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import type { Candle, IndicatorSeries, Subplot, Trade } from "@/lib/types";

interface ChartPanelProps {
  candles: Candle[];
  indicators: IndicatorSeries;
  trades: Trade[];
  subplot: Subplot;
  onSubplotChange: (s: Subplot) => void;
}

const CHART_OPTIONS = {
  layout: {
    background: { type: ColorType.Solid, color: "transparent" },
    textColor: "#8fa8c7",
    fontFamily: "Space Grotesk, system-ui, sans-serif",
    fontSize: 11,
  },
  grid: {
    vertLines: { color: "rgba(145,191,255,0.06)" },
    horzLines: { color: "rgba(145,191,255,0.06)" },
  },
  crosshair: { mode: CrosshairMode.Normal },
  rightPriceScale: { borderColor: "rgba(145,191,255,0.12)" },
  timeScale: {
    borderColor: "rgba(145,191,255,0.12)",
    timeVisible: true,
    secondsVisible: false,
  },
};

const SUB_HEIGHT = 110;

export function ChartPanel({ candles, indicators, trades, subplot, onSubplotChange }: ChartPanelProps) {
  const mainRef = useRef<HTMLDivElement>(null);
  const subRef = useRef<HTMLDivElement>(null);

  const mainChart = useRef<IChartApi | null>(null);
  const subChart = useRef<IChartApi | null>(null);

  const candleSeries = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const markerSeries = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const ema9Series = useRef<ISeriesApi<"Line"> | null>(null);
  const ema21Series = useRef<ISeriesApi<"Line"> | null>(null);
  const ema55Series = useRef<ISeriesApi<"Line"> | null>(null);

  const subLineSeries = useRef<ISeriesApi<"Line"> | null>(null);
  const subHistSeries = useRef<ISeriesApi<"Histogram"> | null>(null);
  const subSignalSeries = useRef<ISeriesApi<"Line"> | null>(null);

  // Init charts once
  useEffect(() => {
    if (!mainRef.current || !subRef.current) return;

    const main = createChart(mainRef.current, {
      ...CHART_OPTIONS,
      height: 320,
      width: mainRef.current.clientWidth,
    });
    mainChart.current = main;

    candleSeries.current = main.addSeries(CandlestickSeries, {
      upColor: "#1dd1a1",
      downColor: "#ff6b6b",
      borderUpColor: "#1dd1a1",
      borderDownColor: "#ff6b6b",
      wickUpColor: "#1dd1a1",
      wickDownColor: "#ff6b6b",
    });

    markerSeries.current = createSeriesMarkers(candleSeries.current, []);
    ema9Series.current = main.addSeries(LineSeries, { color: "#7bdff2", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
    ema21Series.current = main.addSeries(LineSeries, { color: "#ffd166", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });
    ema55Series.current = main.addSeries(LineSeries, { color: "#ff9f43", lineWidth: 1, priceLineVisible: false, lastValueVisible: false });

    const sub = createChart(subRef.current, {
      ...CHART_OPTIONS,
      height: SUB_HEIGHT,
      width: subRef.current.clientWidth,
    });
    subChart.current = sub;

    const ro = new ResizeObserver(() => {
      if (mainRef.current) main.applyOptions({ width: mainRef.current.clientWidth });
      if (subRef.current) sub.applyOptions({ width: subRef.current.clientWidth });
    });
    if (mainRef.current) ro.observe(mainRef.current);

    // Sync crosshair
    main.subscribeCrosshairMove((p) => {
      if (p.time) sub.setCrosshairPosition(0, p.time, subLineSeries.current ?? subHistSeries.current!);
    });

    return () => {
      ro.disconnect();
      main.remove();
      sub.remove();
      mainChart.current = null;
      subChart.current = null;
      candleSeries.current = null;
      markerSeries.current = null;
      ema9Series.current = null;
      ema21Series.current = null;
      ema55Series.current = null;
      subLineSeries.current = null;
      subHistSeries.current = null;
      subSignalSeries.current = null;
    };
  }, []);

  // Rebuild subplot when type changes
  useEffect(() => {
    const sub = subChart.current;
    if (!sub) return;

    // Remove old series
    if (subLineSeries.current) { try { sub.removeSeries(subLineSeries.current); } catch { /* ignore */ } subLineSeries.current = null; }
    if (subHistSeries.current) { try { sub.removeSeries(subHistSeries.current); } catch { /* ignore */ } subHistSeries.current = null; }
    if (subSignalSeries.current) { try { sub.removeSeries(subSignalSeries.current); } catch { /* ignore */ } subSignalSeries.current = null; }

    if (subplot === "rsi") {
      subLineSeries.current = sub.addSeries(LineSeries, {
        color: "#7bdff2",
        lineWidth: 2,
        priceScaleId: "right",
        priceFormat: { type: "price", precision: 1, minMove: 0.1 },
      });
    } else {
      subHistSeries.current = sub.addSeries(HistogramSeries, {
        color: "#1dd1a1",
        priceScaleId: "right",
        priceFormat: { type: "price", precision: 2, minMove: 0.01 },
      });
      subSignalSeries.current = sub.addSeries(LineSeries, {
        color: "#ffd166",
        lineWidth: 1,
        priceScaleId: "right",
        priceFormat: { type: "price", precision: 2, minMove: 0.01 },
      });
    }
  }, [subplot]);

  // Update data when candles/indicators change
  useEffect(() => {
    if (!candleSeries.current || candles.length === 0) return;

    const candleData: CandlestickData[] = candles.map((c) => ({
      time: c.time as UTCTimestamp,
      open: c.open,
      high: c.high,
      low: c.low,
      close: c.close,
    }));
    candleSeries.current.setData(candleData);

    const toLine = (arr: (number | null)[]): LineData[] =>
      candles
        .map((c, i) => ({ time: c.time as UTCTimestamp, value: arr[i] ?? NaN }))
        .filter((d) => !isNaN(d.value));

    if (ema9Series.current) ema9Series.current.setData(toLine(indicators.ema9));
    if (ema21Series.current) ema21Series.current.setData(toLine(indicators.ema21));
    if (ema55Series.current) ema55Series.current.setData(toLine(indicators.ema55));

    // Markers
    const markers = trades
      .filter((t) => t.side === "LONG" || t.side === "SHORT" || t.side === "SELL" || t.side === "COVER")
      .sort((a, b) => a.candleTime - b.candleTime)
      .map((t) => ({
        time: t.candleTime as UTCTimestamp,
        position: (t.side === "LONG" || t.side === "SHORT") ? "belowBar" : "aboveBar",
        color: (t.side === "LONG" || t.side === "SELL") ? "#1dd1a1" : "#ff6b6b",
        shape: (t.side === "LONG" || t.side === "SHORT") ? "arrowUp" : "arrowDown",
        text: t.side,
        size: 1,
      } as const));
    markerSeries.current?.setMarkers(markers);

    // Subplot data
    if (subplot === "rsi" && subLineSeries.current) {
      subLineSeries.current.setData(toLine(indicators.rsi14));
    } else if (subplot === "macd") {
      if (subHistSeries.current) {
        const histData: HistogramData[] = candles
          .map((c, i) => {
            const v = indicators.macdHist[i];
            return {
              time: c.time as UTCTimestamp,
              value: v ?? NaN,
              color: v != null && v >= 0 ? "rgba(29,209,161,0.7)" : "rgba(255,107,107,0.7)",
            };
          })
          .filter((d) => !isNaN(d.value));
        subHistSeries.current.setData(histData);
      }
      if (subSignalSeries.current) {
        subSignalSeries.current.setData(toLine(indicators.macdSignal));
      }
    }
  }, [candles, indicators, trades, subplot]);

  return (
    <Card className="col-span-full">
      <CardHeader>
        <CardTitle>
          Chart
          <span className="ml-2 text-[10px] text-brand-muted normal-case tracking-normal">
            EMA <span className="text-brand-blue">9</span> / <span className="text-brand-gold">21</span> / <span className="text-brand-orange">55</span>
          </span>
        </CardTitle>
        <div className="flex gap-1">
          <Button
            size="sm"
            variant={subplot === "rsi" ? "default" : "outline"}
            onClick={() => onSubplotChange("rsi")}
          >
            RSI
          </Button>
          <Button
            size="sm"
            variant={subplot === "macd" ? "default" : "outline"}
            onClick={() => onSubplotChange("macd")}
          >
            MACD
          </Button>
        </div>
      </CardHeader>
      <CardContent className="-mx-1">
        <div ref={mainRef} className="w-full" />
        <div className="mt-0.5 border-t border-white/5">
          <p className="text-[10px] uppercase tracking-widest text-brand-muted px-1 pt-1 pb-0.5">
            {subplot === "rsi" ? "RSI 14" : "MACD 12/26/9"}
          </p>
          <div ref={subRef} className="w-full" />
        </div>
      </CardContent>
    </Card>
  );
}
