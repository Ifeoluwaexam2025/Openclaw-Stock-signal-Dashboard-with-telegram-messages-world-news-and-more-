import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from html import escape
from typing import Optional
from xml.etree import ElementTree

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import yfinance as yf

from paper_trading import (
    DEFAULT_STARTING_BALANCE,
    PaperTradingError,
    calculate_portfolio_value,
    create_paper_account,
    execute_paper_buy,
    execute_paper_sell,
    get_latest_price,
    get_portfolio_snapshots,
    get_positions,
    get_transaction_history,
    normalize_symbol,
    record_portfolio_snapshot,
    reset_paper_account,
)
from signal_performance import (
    confidence_buckets,
    create_signal_snapshot,
    get_signal_history,
    link_signal_to_transaction,
    summarize_signal_performance,
    update_pending_signal_performance,
)


st.set_page_config(page_title="Stock Signal Analyst Dashboard", layout="wide")

DEFAULT_WATCHLIST = [
    "NVDA",
    "TSLA",
    "AAPL",
    "MSFT",
    "AMZN",
    "META",
    "GOOGL",
    "AMD",
    "SMCI",
    "PLTR",
    "SPY",
    "QQQ",
]

DEFAULT_CRYPTO_WATCHLIST = [
    "BTC-USD",
    "ETH-USD",
    "SOL-USD",
    "BNB-USD",
    "XRP-USD",
    "DOGE-USD",
    "ADA-USD",
    "AVAX-USD",
    "LINK-USD",
    "TON-USD",
]

INFLUENTIAL_FIGURES = [
    "Jerome Powell",
    "Powell",
    "Federal Reserve",
    "Fed",
    "Donald Trump",
    "Joe Biden",
    "Elon Musk",
    "Warren Buffett",
    "Jensen Huang",
    "Tim Cook",
    "Satya Nadella",
    "Mark Zuckerberg",
    "Jeff Bezos",
    "Xi Jinping",
    "Vladimir Putin",
    "Christine Lagarde",
    "Janet Yellen",
    "SEC",
    "BlackRock",
    "Binance",
    "Coinbase",
    "Vitalik Buterin",
    "Michael Saylor",
]

POSITIVE_WORDS = {
    "beat",
    "beats",
    "surge",
    "surges",
    "rally",
    "rallies",
    "gain",
    "gains",
    "growth",
    "upgrade",
    "upgraded",
    "bullish",
    "record",
    "strong",
    "optimism",
    "profit",
    "profits",
    "approval",
    "partnership",
    "buyback",
}

NEGATIVE_WORDS = {
    "miss",
    "misses",
    "fall",
    "falls",
    "drop",
    "drops",
    "plunge",
    "plunges",
    "risk",
    "risks",
    "warning",
    "lawsuit",
    "probe",
    "investigation",
    "downgrade",
    "downgraded",
    "bearish",
    "tariff",
    "war",
    "sanction",
    "recession",
    "inflation",
    "layoffs",
    "recall",
}


@dataclass
class SignalSummary:
    ticker: str
    latest_close: float
    latest_signal: str
    latest_reason: str
    latest_date: pd.Timestamp
    rsi: float
    macd: float
    macd_signal: float
    sma_short: float
    sma_long: float
    bollinger_upper: float
    bollinger_middle: float
    bollinger_lower: float
    forecast_direction: str
    analyst_score: int
    risk_factors: str
    strategy_return_pct: float
    buy_hold_return_pct: float
    win_rate_pct: float
    trades: int


def load_env_file() -> None:
    env_path = ".env"
    if not os.path.exists(env_path):
        return

    with open(env_path, "r", encoding="utf-8") as env_file:
        for raw_line in env_file:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


@st.cache_data(ttl=900)
def fetch_stock_data(ticker: str, period: str, interval: str) -> pd.DataFrame:
    data = yf.download(
        ticker,
        period=period,
        interval=interval,
        auto_adjust=True,
        progress=False,
        threads=False,
    )

    if data.empty:
        return data

    if isinstance(data.columns, pd.MultiIndex):
        data.columns = data.columns.get_level_values(0)

    data = data.rename(columns=str.title)
    return data.dropna(subset=["Open", "High", "Low", "Close"])


@st.cache_data(ttl=1800)
def fetch_yahoo_ticker_news(ticker: str, limit: int = 8) -> list[dict]:
    try:
        news_items = yf.Ticker(ticker).news or []
    except Exception:
        return []

    normalized = []
    for item in news_items[:limit]:
        content = item.get("content", item) if isinstance(item, dict) else {}
        title = content.get("title") or item.get("title") or "Untitled"
        publisher = content.get("provider", {}).get("displayName") or item.get("publisher") or "Yahoo Finance"
        link = content.get("canonicalUrl", {}).get("url") or item.get("link") or ""
        publish_time = content.get("pubDate") or item.get("providerPublishTime") or ""
        if isinstance(publish_time, (int, float)):
            publish_time = datetime.fromtimestamp(publish_time, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        summary = content.get("summary") or item.get("summary") or ""
        normalized.append(
            {
                "title": title,
                "source": publisher,
                "url": link,
                "published": str(publish_time),
                "summary": summary,
                "sentiment": estimate_text_sentiment(f"{title} {summary}"),
            }
        )
    return normalized


@st.cache_data(ttl=1800)
def fetch_yahoo_market_rss(limit: int = 12) -> list[dict]:
    # Lightweight fallback for broad market/business news without requiring another package.
    urls = [
        "https://finance.yahoo.com/news/rssindex",
        "https://news.yahoo.com/rss/business",
        "https://news.yahoo.com/rss/world",
    ]
    items: list[dict] = []
    for url in urls:
        try:
            response = requests.get(url, timeout=12, headers={"User-Agent": "stock-signal-dashboard/1.0"})
            response.raise_for_status()
            root = ElementTree.fromstring(response.content)
        except Exception:
            continue

        for item in root.findall(".//item"):
            title = item.findtext("title", default="Untitled")
            summary = item.findtext("description", default="")
            link = item.findtext("link", default="")
            published = item.findtext("pubDate", default="")
            text = f"{title} {summary}"
            items.append(
                {
                    "title": title,
                    "source": "Yahoo News/Finance",
                    "url": link,
                    "published": published,
                    "summary": summary,
                    "sentiment": estimate_text_sentiment(text),
                    "impact": classify_market_impact(text),
                    "influential_figure": find_influential_figure(text),
                }
            )
    return dedupe_news(items)[:limit]


@st.cache_data(ttl=1800)
def fetch_alpha_vantage_news(api_key: str, tickers: str = "", limit: int = 20) -> list[dict]:
    if not api_key:
        return []

    params = {
        "function": "NEWS_SENTIMENT",
        "apikey": api_key,
        "limit": str(limit),
        "sort": "LATEST",
        "topics": "financial_markets,economy_macro,economy_monetary,earnings,technology",
    }
    if tickers:
        params["tickers"] = tickers

    try:
        response = requests.get("https://www.alphavantage.co/query", params=params, timeout=15)
        response.raise_for_status()
        payload = response.json()
    except Exception:
        return []

    feed = payload.get("feed", []) if isinstance(payload, dict) else []
    items = []
    for item in feed[:limit]:
        title = item.get("title", "Untitled")
        summary = item.get("summary", "")
        sentiment_label = item.get("overall_sentiment_label", "Neutral")
        items.append(
            {
                "title": title,
                "source": item.get("source", "Alpha Vantage"),
                "url": item.get("url", ""),
                "published": item.get("time_published", ""),
                "summary": summary,
                "sentiment": sentiment_label,
                "impact": classify_market_impact(f"{title} {summary}"),
                "influential_figure": find_influential_figure(f"{title} {summary}"),
            }
        )
    return items


@st.cache_data(ttl=1800)
def fetch_crypto_news(limit: int = 15) -> list[dict]:
    urls = [
        "https://www.coindesk.com/arc/outboundfeeds/rss/",
        "https://cointelegraph.com/rss",
    ]
    items: list[dict] = []
    for url in urls:
        try:
            response = requests.get(url, timeout=12, headers={"User-Agent": "stock-crypto-dashboard/1.0"})
            response.raise_for_status()
            root = ElementTree.fromstring(response.content)
        except Exception:
            continue
        for item in root.findall(".//item"):
            title = item.findtext("title", default="Untitled")
            summary = item.findtext("description", default="")
            link = item.findtext("link", default="")
            published = item.findtext("pubDate", default="")
            text = f"{title} {summary}"
            items.append(
                {
                    "title": title,
                    "source": "Crypto RSS",
                    "url": link,
                    "published": published,
                    "summary": summary,
                    "sentiment": estimate_text_sentiment(text),
                    "impact": classify_crypto_impact(text),
                    "influential_figure": find_influential_figure(text),
                }
            )
    return enrich_news_items(dedupe_news(items))[:limit]


def is_crypto_ticker(ticker: str) -> bool:
    return ticker.upper().endswith("-USD") and ticker.upper().split("-", 1)[0] in {"BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "AVAX", "LINK", "TON"}


def classify_crypto_impact(text: str) -> str:
    lowered = text.lower()
    if any(word in lowered for word in ["sec", "regulation", "lawsuit", "etf", "ban", "compliance"]):
        return "Crypto regulation"
    if any(word in lowered for word in ["hack", "exploit", "exchange", "binance", "coinbase", "wallet"]):
        return "Exchange / security"
    if any(word in lowered for word in ["stablecoin", "depeg", "tether", "usdc"]):
        return "Stablecoin risk"
    if any(word in lowered for word in ["liquidation", "funding", "leverage", "whale"]):
        return "Leverage / whale flow"
    if any(word in lowered for word in ["bitcoin", "btc", "ethereum", "solana"]):
        return "Major crypto market"
    return "Crypto market"


def crypto_risk_adjustment(summary: SignalSummary, data: pd.DataFrame, crypto_news: list[dict]) -> dict:
    latest = data.iloc[-1]
    atr_pct = safe_float(latest.get("Atr Pct"))
    volatility = float(data["Close"].pct_change().tail(20).std() * np.sqrt(365) * 100)
    negative_regulatory = any(item.get("impact") in ["Crypto regulation", "Exchange / security", "Stablecoin risk"] and str(item.get("sentiment", "")).lower() == "bearish" for item in crypto_news)
    risk_penalty = 0
    factors = []
    if volatility > 80:
        risk_penalty += 15
        factors.append("extreme crypto volatility")
    elif volatility > 50:
        risk_penalty += 8
        factors.append("high crypto volatility")
    if not np.isnan(atr_pct) and atr_pct > 6:
        risk_penalty += 8
        factors.append("large ATR relative to price")
    if negative_regulatory:
        risk_penalty += 10
        factors.append("negative regulation/security headline")
    return {"risk_penalty": risk_penalty, "factors": factors or ["normal 24/7 crypto market risk"], "volatility_pct": volatility}


def scan_crypto_watchlist(tickers: list[str], period: str, interval: str, fast_ema: int, slow_ema: int, rsi_window: int, sma_short: int, sma_long: int, bollinger_window: int, crypto_news: list[dict]) -> pd.DataFrame:
    scan = scan_watchlist(tickers, period, interval, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window)
    if scan.empty:
        return scan
    adjusted_rows = []
    for _, row in scan.iterrows():
        ticker = row["Ticker"]
        data = fetch_stock_data(ticker, period, interval)
        if data.empty:
            adjusted_rows.append(row)
            continue
        enriched = add_indicators(data, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window)
        summary = summarize_signal(ticker, enriched)
        adjustment = crypto_risk_adjustment(summary, enriched, crypto_news)
        row = row.copy()
        row["Asset Type"] = "Crypto"
        row["Crypto Volatility %"] = round(adjustment["volatility_pct"], 2)
        row["Crypto Risk Factors"] = ", ".join(adjustment["factors"])
        if pd.notna(row.get("Confidence %")):
            row["Confidence %"] = max(25, int(row["Confidence %"] - adjustment["risk_penalty"]))
        if adjustment["risk_penalty"] >= 15 and row.get("Signal") == "BUY":
            row["Signal"] = "HOLD"
            row["Justification"] = str(row.get("Justification", "")) + "; crypto risk reduced BUY to HOLD"
        adjusted_rows.append(row)
    return pd.DataFrame(adjusted_rows)


def crypto_daily_report(crypto_scan: pd.DataFrame, crypto_news: list[dict]) -> str:
    if crypto_scan.empty:
        return "Crypto report unavailable because no crypto data loaded."
    buys = ", ".join(crypto_scan[crypto_scan["Signal"] == "BUY"]["Ticker"].head(5).tolist()) or "No strong crypto buys"
    high_risk = ", ".join(crypto_scan[crypto_scan["Risk Level"].isin(["High", "Very High"])] ["Ticker"].head(5).tolist()) or "No extreme risk flags"
    top_news = crypto_news[0].get("title", "No crypto headline available") if crypto_news else "No crypto headline available"
    return f"Crypto daily report: Opportunities: {buys}. High-risk assets: {high_risk}. Top crypto headline: {top_news}. Crypto trades 24/7, so signals should be sized more cautiously than stock signals."


def dedupe_news(items: list[dict]) -> list[dict]:
    seen = set()
    result = []
    for item in items:
        key = (item.get("title") or "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def estimate_text_sentiment(text: str) -> str:
    lowered = text.lower()
    positive = sum(1 for word in POSITIVE_WORDS if word in lowered)
    negative = sum(1 for word in NEGATIVE_WORDS if word in lowered)
    if positive > negative:
        return "Bullish"
    if negative > positive:
        return "Bearish"
    return "Neutral"


def classify_market_impact(text: str) -> str:
    lowered = text.lower()
    if any(word in lowered for word in ["fed", "rate", "inflation", "cpi", "jobs", "treasury", "recession"]):
        return "Macro / rates"
    if any(word in lowered for word in ["war", "tariff", "sanction", "election", "geopolitical", "oil"]):
        return "Geopolitical"
    if any(word in lowered for word in ["earnings", "revenue", "profit", "guidance", "forecast"]):
        return "Corporate earnings"
    if any(word in lowered for word in ["ai", "chip", "semiconductor", "technology", "cyber"]):
        return "Technology / sector"
    return "General market"


def find_influential_figure(text: str) -> str:
    lowered = text.lower()
    for name in INFLUENTIAL_FIGURES:
        if name.lower() in lowered:
            return name
    return ""


def calculate_rsi(close: pd.Series, window: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1 / window, min_periods=window, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


def add_indicators(
    data: pd.DataFrame,
    fast_ema: int,
    slow_ema: int,
    rsi_window: int,
    sma_short: int,
    sma_long: int,
    bollinger_window: int,
) -> pd.DataFrame:
    enriched = data.copy()
    enriched["Fast Ema"] = enriched["Close"].ewm(span=fast_ema, adjust=False).mean()
    enriched["Slow Ema"] = enriched["Close"].ewm(span=slow_ema, adjust=False).mean()
    enriched["Rsi"] = calculate_rsi(enriched["Close"], rsi_window)
    enriched["Sma Short"] = enriched["Close"].rolling(sma_short).mean()
    enriched["Sma Long"] = enriched["Close"].rolling(sma_long).mean()
    enriched["Macd"] = enriched["Close"].ewm(span=12, adjust=False).mean() - enriched["Close"].ewm(span=26, adjust=False).mean()
    enriched["Macd Signal"] = enriched["Macd"].ewm(span=9, adjust=False).mean()
    enriched["Macd Histogram"] = enriched["Macd"] - enriched["Macd Signal"]
    enriched["Bollinger Middle"] = enriched["Close"].rolling(bollinger_window).mean()
    bollinger_std = enriched["Close"].rolling(bollinger_window).std()
    enriched["Bollinger Upper"] = enriched["Bollinger Middle"] + (2 * bollinger_std)
    enriched["Bollinger Lower"] = enriched["Bollinger Middle"] - (2 * bollinger_std)

    high_low = enriched["High"] - enriched["Low"]
    high_close = (enriched["High"] - enriched["Close"].shift()).abs()
    low_close = (enriched["Low"] - enriched["Close"].shift()).abs()
    true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
    enriched["Atr"] = true_range.rolling(14).mean()
    enriched["Atr Pct"] = (enriched["Atr"] / enriched["Close"]) * 100

    up_move = enriched["High"].diff()
    down_move = -enriched["Low"].diff()
    plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
    plus_di = 100 * pd.Series(plus_dm, index=enriched.index).rolling(14).sum() / true_range.rolling(14).sum()
    minus_di = 100 * pd.Series(minus_dm, index=enriched.index).rolling(14).sum() / true_range.rolling(14).sum()
    dx = ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)) * 100
    enriched["Adx"] = dx.rolling(14).mean()
    return apply_decision_logic(enriched)


def apply_decision_logic(enriched: pd.DataFrame) -> pd.DataFrame:
    enriched = enriched.copy()
    scores = []
    reasons = []
    signals = []
    directions = []
    risks = []

    for idx, row in enriched.iterrows():
        score = 0
        row_reasons = []
        row_risks = []

        if pd.notna(row["Rsi"]):
            if row["Rsi"] < 30:
                score += 2
                row_reasons.append("RSI is oversold")
            elif row["Rsi"] > 70:
                score -= 2
                row_reasons.append("RSI is overbought")
                row_risks.append("overbought momentum reversal")

        if pd.notna(row["Macd"]) and pd.notna(row["Macd Signal"]):
            previous = enriched.loc[:idx].iloc[-2] if len(enriched.loc[:idx]) > 1 else None
            if previous is not None and row["Macd"] > row["Macd Signal"] and previous["Macd"] <= previous["Macd Signal"]:
                score += 2
                row_reasons.append("MACD crossed bullish")
            elif previous is not None and row["Macd"] < row["Macd Signal"] and previous["Macd"] >= previous["Macd Signal"]:
                score -= 2
                row_reasons.append("MACD crossed bearish")
            elif row["Macd"] > row["Macd Signal"]:
                score += 1
                row_reasons.append("MACD remains bullish")
            else:
                score -= 1
                row_reasons.append("MACD remains bearish")

        if pd.notna(row["Sma Short"]) and pd.notna(row["Sma Long"]):
            if row["Sma Short"] > row["Sma Long"]:
                score += 1
                row_reasons.append("short SMA is above long SMA")
            else:
                score -= 1
                row_reasons.append("short SMA is below long SMA")

        if pd.notna(row["Bollinger Upper"]) and pd.notna(row["Bollinger Lower"]):
            if row["Close"] <= row["Bollinger Lower"]:
                score += 1
                row_reasons.append("price is near/below lower Bollinger Band")
            elif row["Close"] >= row["Bollinger Upper"]:
                score -= 1
                row_reasons.append("price is near/above upper Bollinger Band")
                row_risks.append("price stretched above Bollinger range")

        if score >= 2:
            signal = "BUY"
            direction = "Bullish"
        elif score <= -2:
            signal = "SELL"
            direction = "Bearish"
        else:
            signal = "HOLD"
            direction = "Sideways / mixed"

        scores.append(score)
        signals.append(signal)
        directions.append(direction)
        reasons.append("; ".join(row_reasons) if row_reasons else "Not enough indicator confirmation yet.")
        risks.append(", ".join(row_risks) if row_risks else "normal market volatility; headline risk")

    enriched["Analyst Score"] = scores
    enriched["Signal"] = signals
    enriched["Forecast Direction"] = directions
    enriched["Signal Reason"] = reasons
    enriched["Risk Factors"] = risks
    return enriched


def summarize_signal(ticker: str, data: pd.DataFrame) -> SignalSummary:
    latest = data.iloc[-1]
    latest_date = data.index[-1]
    stats = backtest(data)

    return SignalSummary(
        ticker=ticker,
        latest_close=float(latest["Close"]),
        latest_signal=str(latest["Signal"]),
        latest_reason=str(latest["Signal Reason"]),
        latest_date=pd.Timestamp(latest_date),
        rsi=safe_float(latest.get("Rsi")),
        macd=safe_float(latest.get("Macd")),
        macd_signal=safe_float(latest.get("Macd Signal")),
        sma_short=safe_float(latest.get("Sma Short")),
        sma_long=safe_float(latest.get("Sma Long")),
        bollinger_upper=safe_float(latest.get("Bollinger Upper")),
        bollinger_middle=safe_float(latest.get("Bollinger Middle")),
        bollinger_lower=safe_float(latest.get("Bollinger Lower")),
        forecast_direction=str(latest["Forecast Direction"]),
        analyst_score=int(latest["Analyst Score"]),
        risk_factors=str(latest["Risk Factors"]),
        strategy_return_pct=stats["strategy_return_pct"],
        buy_hold_return_pct=stats["buy_hold_return_pct"],
        win_rate_pct=stats["win_rate_pct"],
        trades=stats["trades"],
    )


def safe_float(value) -> float:
    if pd.isna(value):
        return np.nan
    return float(value)


def confidence_score(summary: SignalSummary, news_items: list[dict] | None = None, risk_score: int | None = None) -> int:
    base = 50 + min(30, abs(summary.analyst_score) * 7)
    if news_items:
        sentiment = news_sentiment_score(news_items)
        if summary.latest_signal == "BUY" and sentiment > 0:
            base += 8
        elif summary.latest_signal == "SELL" and sentiment < 0:
            base += 8
        elif sentiment != 0:
            base -= 5
    if risk_score is not None:
        base -= max(0, risk_score - 50) * 0.25
    return int(max(35, min(95, round(base))))


def news_sentiment_score(items: list[dict]) -> int:
    score = 0
    for item in items:
        label = str(item.get("sentiment", "Neutral")).lower()
        if "bullish" in label or label == "positive":
            score += 1
        elif "bearish" in label or label == "negative":
            score -= 1
    return score


def detect_event_type(text: str) -> str:
    lowered = text.lower()
    event_map = {
        "Fed Rate Decision": ["fed", "fomc", "rate decision", "interest rate"],
        "Inflation": ["inflation", "cpi", "ppi", "prices"],
        "War / Geopolitics": ["war", "missile", "geopolitical", "sanction"],
        "Oil Prices": ["oil", "opec", "crude"],
        "GDP": ["gdp", "gross domestic"],
        "Employment": ["payroll", "jobs", "unemployment", "employment"],
        "Earnings": ["earnings", "revenue", "profit", "guidance"],
        "CEO / Leadership": ["ceo", "resigns", "steps down", "leadership"],
        "Stock Split": ["stock split", "split shares"],
        "Dividend": ["dividend"],
        "Product Launch": ["launch", "unveils", "announces", "product"],
    }
    for event, keys in event_map.items():
        if any(key in lowered for key in keys):
            return event
    return "General News"


def score_news_impact(item: dict) -> dict:
    text = f"{item.get('title','')} {item.get('summary','')}"
    impact = classify_market_impact(text)
    event = detect_event_type(text)
    figure = find_influential_figure(text)
    score = 2
    if impact in ["Macro / rates", "Geopolitical", "Corporate earnings"]:
        score += 2
    if event != "General News":
        score += 1
    if figure:
        score += 1
    if item.get("sentiment") not in [None, "Neutral", "neutral"]:
        score += 1
    return {**item, "impact": impact, "event_type": event, "importance_score": min(5, score), "influential_figure": item.get("influential_figure") or figure}


def enrich_news_items(items: list[dict]) -> list[dict]:
    return sorted([score_news_impact(item) for item in items], key=lambda x: x.get("importance_score", 0), reverse=True)


def technical_agent(summary: SignalSummary) -> dict:
    strength = max(0, min(100, 50 + summary.analyst_score * 10))
    return {
        "agent": "Technical Analyst",
        "technical_strength": int(strength),
        "trend": summary.forecast_direction,
        "momentum": "Strong" if abs(summary.analyst_score) >= 3 else "Moderate" if abs(summary.analyst_score) >= 1 else "Weak/Mixed",
        "signal": summary.latest_signal,
        "reason": summary.latest_reason,
    }


def news_agent(items: list[dict]) -> dict:
    enriched = enrich_news_items(items)
    sentiment = news_sentiment_score(enriched)
    label = "Positive" if sentiment > 0 else "Negative" if sentiment < 0 else "Neutral"
    return {
        "agent": "News Analyst",
        "sentiment": label,
        "market_impact": enriched[0].get("impact", "General market") if enriched else "No fresh news",
        "importance_score": enriched[0].get("importance_score", 0) if enriched else 0,
        "top_event": enriched[0].get("event_type", "None") if enriched else "None",
        "top_headline": enriched[0].get("title", "No headline available") if enriched else "No headline available",
        "ranked_news": enriched,
    }


def risk_agent(summary: SignalSummary, data: pd.DataFrame) -> dict:
    latest = data.iloc[-1]
    atr_pct = safe_float(latest.get("Atr Pct"))
    adx = safe_float(latest.get("Adx"))
    volatility = float(data["Close"].pct_change().tail(20).std() * np.sqrt(252) * 100)
    risk = 35
    if not np.isnan(atr_pct):
        risk += min(25, atr_pct * 4)
    if volatility > 35:
        risk += 20
    elif volatility > 22:
        risk += 10
    if summary.latest_signal == "SELL":
        risk += 10
    if not np.isnan(adx) and adx < 18:
        risk += 8
    risk = int(max(10, min(95, risk)))
    label = "Low" if risk < 35 else "Medium" if risk < 60 else "High" if risk < 80 else "Very High"
    return {"agent": "Risk Analyst", "risk_score": risk, "risk_level": label, "atr_pct": atr_pct, "adx": adx, "volatility_pct": volatility}


def market_regime(data: pd.DataFrame) -> dict:
    if len(data) < 60:
        return {"regime": "Insufficient data", "strategy_note": "Use shorter-term caution."}
    latest = data.iloc[-1]
    vol = float(data["Close"].pct_change().tail(20).std() * np.sqrt(252) * 100)
    if latest["Sma Short"] > latest["Sma Long"] and vol < 25:
        regime = "Bull Market / Uptrend"
        note = "Trend-following signals deserve more weight."
    elif latest["Sma Short"] < latest["Sma Long"] and vol > 25:
        regime = "Bear / High Volatility"
        note = "Reduce position size and demand stronger confirmation."
    elif vol > 30:
        regime = "High Volatility"
        note = "Expect wider swings; risk controls matter more."
    else:
        regime = "Sideways / Low Volatility"
        note = "Mean-reversion and patience may work better than breakouts."
    return {"regime": regime, "strategy_note": note, "volatility_pct": vol}


def forecast_agent(summary: SignalSummary, tech: dict, news: dict, risk: dict) -> dict:
    confidence = confidence_score(summary, news.get("ranked_news", []), risk["risk_score"])
    expected_move = (summary.analyst_score * 0.7) - max(0, risk["risk_score"] - 60) * 0.03
    if news["sentiment"] == "Positive":
        expected_move += 0.6
    elif news["sentiment"] == "Negative":
        expected_move -= 0.6
    return {
        "agent": "Forecast Agent",
        "decision": summary.latest_signal,
        "confidence": confidence,
        "next_5_day_direction": "Up" if expected_move > 0.8 else "Down" if expected_move < -0.8 else "Sideways",
        "estimated_5_day_move_pct": round(expected_move, 2),
        "reasoning": f"Technical strength {tech['technical_strength']}/100, news sentiment {news['sentiment']}, risk {risk['risk_level']}.",
    }


def run_ai_analyst_pipeline(summary: SignalSummary, data: pd.DataFrame, news_items: list[dict]) -> dict:
    tech = technical_agent(summary)
    news = news_agent(news_items)
    risk = risk_agent(summary, data)
    regime = market_regime(data)
    forecast = forecast_agent(summary, tech, news, risk)
    return {"technical": tech, "news": news, "risk": risk, "regime": regime, "forecast": forecast}


def correlation_insights(scan: pd.DataFrame, market_news: list[dict]) -> list[str]:
    text = " ".join([str(item.get("title", "")) for item in market_news]).lower()
    insights = []
    if "oil" in text or "opec" in text:
        insights.append("Oil shock detected: energy stocks may benefit while airlines/transports may face margin pressure.")
    if "rate" in text or "fed" in text or "inflation" in text:
        insights.append("Rates/inflation theme detected: banks may react positively to higher rates, while long-duration tech can be pressured.")
    if "chip" in text or "ai" in text or "semiconductor" in text:
        insights.append("AI/semiconductor theme detected: NVDA, AMD, SMCI and QQQ may show correlated movement.")
    if not insights:
        insights.append("No major cross-asset correlation event detected from current headlines.")
    return insights


def portfolio_analyzer(scan: pd.DataFrame) -> dict:
    sector_map = {
        "AAPL": "Technology", "MSFT": "Technology", "NVDA": "Technology", "AMD": "Technology", "SMCI": "Technology", "META": "Communication", "GOOGL": "Communication",
        "AMZN": "Consumer", "TSLA": "Consumer", "PLTR": "Technology", "SPY": "ETF", "QQQ": "ETF",
    }
    sectors = scan["Ticker"].map(lambda x: sector_map.get(str(x), "Other")).value_counts(normalize=True) * 100
    tech_exposure = float(sectors.get("Technology", 0) + sectors.get("Communication", 0))
    sell_ratio = float((scan["Signal"] == "SELL").mean() * 100) if not scan.empty else 0
    health = int(max(10, min(100, 90 - max(0, tech_exposure - 45) * 0.6 - sell_ratio * 0.4)))
    recommendations = []
    if tech_exposure > 60:
        recommendations.append("Reduce concentrated technology/AI exposure or balance with ETFs/defensive sectors.")
    if sell_ratio > 30:
        recommendations.append("Several holdings show sell signals; review risk and avoid adding exposure blindly.")
    if not recommendations:
        recommendations.append("Portfolio watchlist appears reasonably balanced for a research prototype.")
    return {"health_score": health, "technology_exposure_pct": round(tech_exposure, 1), "sector_breakdown": sectors.round(1).to_dict(), "recommendations": recommendations}


def daily_market_briefing(scan: pd.DataFrame, pipeline: dict, market_news: list[dict]) -> str:
    buys = ", ".join(scan[scan["Signal"] == "BUY"]["Ticker"].head(5).tolist()) or "No strong buys"
    sells = ", ".join(scan[scan["Signal"] == "SELL"]["Ticker"].head(5).tolist()) or "No urgent sells"
    risks = "; ".join(correlation_insights(scan, market_news))
    headline = market_news[0].get("title", "No headline available") if market_news else "No headline available"
    return f"Good morning Joseph. Market regime: {pipeline['regime']['regime']}. Opportunities: {buys}. Caution list: {sells}. Biggest risk theme: {risks} Top headline: {headline}"


def call_chat_llm(question: str, context: dict) -> str | None:
    llm_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not llm_key:
        return None
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")
    try:
        response = requests.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={"Authorization": f"Bearer {llm_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "temperature": 0.35,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "You are a friendly AI market analyst assistant inside a research dashboard. "
                            "You can hold basic conversation and solve logical questions. For finance questions, use only supplied context; "
                            "do not invent prices, news, or signals. Always remind that outputs are research, not financial advice when discussing investments."
                        ),
                    },
                    {"role": "user", "content": f"Context JSON:\n{json.dumps(context, default=str)[:12000]}\n\nQuestion: {question}"},
                ],
            },
            timeout=20,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"].strip()
    except Exception:
        return None


def find_asset_row(question: str, combined: pd.DataFrame) -> Optional[pd.Series]:
    if combined.empty or "Ticker" not in combined.columns:
        return None
    q = question.upper()
    for _, row in combined.iterrows():
        ticker = str(row.get("Ticker", "")).upper()
        base = ticker.split("-", 1)[0]
        if ticker and (ticker in q or f" {base} " in f" {q} "):
            return row
    return None


def answer_logic_question(question: str) -> str | None:
    q = question.lower().strip()
    if any(greet in q for greet in ["hello", "hi", "hey", "good morning", "good afternoon", "good evening"]):
        return "Hey Joseph 👋 I’m here. I can chat normally, reason through logic questions, and also analyze stocks or crypto from the dashboard context."
    if any(phrase in q for phrase in ["how are you", "what can you do", "who are you"]):
        return "I’m doing well — running as your market analyst assistant. I can explain signals, compare assets, discuss crypto risk, summarize news, answer basic questions, and reason through logical problems step by step."
    if any(word in q for word in ["thank", "thanks", "appreciate"]):
        return "You’re welcome, Joseph. Keep the questions coming — market or non-market."
    if "if" in q and "then" in q:
        return "Logical structure detected: start by accepting the condition after 'if', then apply the consequence after 'then'. If you give me the exact propositions, I’ll evaluate whether the conclusion follows validly."
    if any(word in q for word in ["logic", "logical", "reason", "riddle", "puzzle"]):
        return "I can reason through that. Break the statement into premises, identify the conclusion, then check whether each premise supports it without contradiction. Send the exact question and I’ll solve it step by step."
    return None


def answer_ai_chat(
    question: str,
    summary: SignalSummary,
    pipeline: dict,
    scan: pd.DataFrame,
    crypto_scan: pd.DataFrame | None = None,
    crypto_news: list[dict] | None = None,
) -> str:
    q = question.lower()
    combined = pd.concat([scan, crypto_scan], ignore_index=True) if crypto_scan is not None and not crypto_scan.empty else scan
    selected_type = "crypto coin" if is_crypto_ticker(summary.ticker) else "stock/ETF"
    matched_row = find_asset_row(question, combined)

    conversational = answer_logic_question(question)
    market_terms = ["stock", "crypto", "coin", "btc", "eth", "buy", "sell", "hold", "risk", "safe", "signal", "market", "price", "portfolio", "compare", "bullish", "bearish"]
    if conversational and not any(term in q for term in market_terms):
        return conversational

    if matched_row is not None:
        ticker = matched_row.get("Ticker", "Asset")
        asset_type = "crypto coin" if is_crypto_ticker(str(ticker)) else "stock/ETF"
        if any(word in q for word in ["why", "bullish", "bearish", "buy", "sell", "hold", "signal"]):
            return (
                f"{ticker} is currently treated as a {asset_type}. Signal: {matched_row.get('Signal', 'n/a')}. "
                f"Confidence: {matched_row.get('Confidence %', 'n/a')}%. Risk: {matched_row.get('Risk Level', 'n/a')} "
                f"({matched_row.get('Risk Score', 'n/a')}/100). 5-day forecast: {matched_row.get('5-Day Forecast', 'n/a')}. "
                f"Reason: {matched_row.get('Justification', 'No justification available')}. Research only, not financial advice."
            )

    if any(word in q for word in ["crypto", "coin", "bitcoin", "btc", "ethereum", "eth", "solana", "sol"]):
        if crypto_scan is None or crypto_scan.empty:
            return "Crypto analysis is enabled, but no crypto scan data is loaded yet. Add crypto tickers in the sidebar watchlist."
        safest = crypto_scan.sort_values("Risk Score", ascending=True).head(3)["Ticker"].tolist() if "Risk Score" in crypto_scan.columns else crypto_scan.head(3)["Ticker"].tolist()
        buys = crypto_scan[crypto_scan["Signal"] == "BUY"]["Ticker"].head(5).tolist()
        top_news = crypto_news[0].get("title", "No crypto headline available") if crypto_news else "No crypto headline available"
        if any(word in q for word in ["risk", "risky", "safe", "safest"]):
            return f"Crypto risk view: lowest-risk crypto candidates right now are {', '.join(safest)}. Crypto confidence is reduced when volatility, ATR, regulation/security news, or exchange-risk headlines rise. Top crypto headline: {top_news}"
        return f"Crypto analyst view: current crypto opportunities are {', '.join(buys) if buys else 'no strong crypto BUY signals'}. Safest candidates: {', '.join(safest)}. Top crypto headline: {top_news}. Crypto trades 24/7, so position sizing should be more cautious than stocks."

    if "compare" in q:
        leaders = combined.sort_values(["Confidence %", "Score"], ascending=False, na_position="last").head(5)["Ticker"].tolist() if not combined.empty else []
        return f"Comparison view: strongest current candidates by confidence/score are {', '.join(leaders) if leaders else 'none loaded'}. Use Market Scanner to compare RSI, MACD, risk score, confidence, and 5-day forecast across stocks and crypto."

    if "safe" in q or "risk" in q:
        safest = combined.sort_values("Risk Score", ascending=True).head(5)["Ticker"].tolist() if "Risk Score" in combined.columns and not combined.empty else combined.head(5)["Ticker"].tolist()
        return f"Lowest-risk assets in the current combined scan: {', '.join(safest)}. Risk is based on volatility, ATR, ADX, signal state, and crypto-specific volatility adjustments where applicable."

    if "why" in q or "bullish" in q or "sell" in q or "buy" in q or "signal" in q:
        extra = " Crypto-specific risk adjustments are applied because it trades 24/7." if selected_type == "crypto coin" else ""
        return f"{summary.ticker} is a {selected_type} rated {pipeline['forecast']['decision']} with {pipeline['forecast']['confidence']}% confidence. 5-day forecast: {pipeline['forecast']['next_5_day_direction']} ({pipeline['forecast']['estimated_5_day_move_pct']}%). Reason: {summary.latest_reason}. News view: {pipeline['news']['sentiment']}. Risk: {pipeline['risk']['risk_level']}.{extra}"

    context = {
        "selected_asset": summary.ticker,
        "selected_type": selected_type,
        "decision": pipeline["forecast"],
        "risk": pipeline["risk"],
        "top_assets": combined.head(8).to_dict("records") if not combined.empty else [],
    }
    llm_answer = call_chat_llm(question, context)
    if llm_answer:
        return llm_answer

    if conversational:
        return conversational
    return f"I can help with that. Current selected asset: {summary.ticker} ({selected_type}). Decision {pipeline['forecast']['decision']}, confidence {pipeline['forecast']['confidence']}%, 5-day direction {pipeline['forecast']['next_5_day_direction']}. You can also ask me a normal logic question, crypto risk question, or to compare assets."


def build_chart(data: pd.DataFrame, ticker: str) -> go.Figure:
    figure = go.Figure()
    figure.add_trace(
        go.Candlestick(
            x=data.index,
            open=data["Open"],
            high=data["High"],
            low=data["Low"],
            close=data["Close"],
            name=ticker,
            increasing_line_color="#159947",
            increasing_fillcolor="#159947",
            decreasing_line_color="#d9382e",
            decreasing_fillcolor="#d9382e",
        )
    )
    figure.add_trace(go.Scatter(x=data.index, y=data["Fast Ema"], name="Fast EMA", line=dict(color="#2563eb")))
    figure.add_trace(go.Scatter(x=data.index, y=data["Slow Ema"], name="Slow EMA", line=dict(color="#f59e0b")))
    figure.add_trace(go.Scatter(x=data.index, y=data["Sma Short"], name="Short SMA", line=dict(color="#7c3aed")))
    figure.add_trace(go.Scatter(x=data.index, y=data["Sma Long"], name="Long SMA", line=dict(color="#0f766e")))
    figure.add_trace(go.Scatter(x=data.index, y=data["Bollinger Upper"], name="BB Upper", line=dict(color="#94a3b8", dash="dot")))
    figure.add_trace(go.Scatter(x=data.index, y=data["Bollinger Lower"], name="BB Lower", line=dict(color="#94a3b8", dash="dot")))

    buys = data[data["Signal"] == "BUY"]
    sells = data[data["Signal"] == "SELL"]

    figure.add_trace(
        go.Scatter(
            x=buys.index,
            y=buys["Low"] * 0.995,
            mode="markers",
            name="Buy",
            marker=dict(symbol="triangle-up", color="#00a65a", size=12),
        )
    )
    figure.add_trace(
        go.Scatter(
            x=sells.index,
            y=sells["High"] * 1.005,
            mode="markers",
            name="Sell",
            marker=dict(symbol="triangle-down", color="#e02424", size=12),
        )
    )

    figure.update_layout(
        height=650,
        margin=dict(l=20, r=20, t=30, b=20),
        xaxis_rangeslider_visible=False,
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        paper_bgcolor="#07111f",
        plot_bgcolor="#07111f",
        font=dict(color="#d8e2ef"),
        xaxis=dict(gridcolor="#162337"),
        yaxis=dict(gridcolor="#162337"),
    )
    return figure


def build_macd_chart(data: pd.DataFrame) -> go.Figure:
    figure = go.Figure()
    figure.add_trace(go.Scatter(x=data.index, y=data["Macd"], name="MACD", line=dict(color="#2563eb")))
    figure.add_trace(go.Scatter(x=data.index, y=data["Macd Signal"], name="Signal", line=dict(color="#f97316")))
    figure.add_trace(go.Bar(x=data.index, y=data["Macd Histogram"], name="Histogram", marker_color="#94a3b8"))
    figure.update_layout(
        height=280,
        margin=dict(l=20, r=20, t=20, b=20),
        legend=dict(orientation="h"),
        paper_bgcolor="#07111f",
        plot_bgcolor="#07111f",
        font=dict(color="#d8e2ef"),
        xaxis=dict(gridcolor="#162337"),
        yaxis=dict(gridcolor="#162337"),
    )
    return figure


def backtest(data: pd.DataFrame) -> dict[str, float]:
    position = 0
    entry_price: Optional[float] = None
    returns: list[float] = []

    for _, row in data.iterrows():
        if row["Signal"] == "BUY" and position == 0:
            position = 1
            entry_price = float(row["Close"])
        elif row["Signal"] == "SELL" and position == 1 and entry_price:
            returns.append((float(row["Close"]) - entry_price) / entry_price)
            position = 0
            entry_price = None

    if position == 1 and entry_price:
        returns.append((float(data.iloc[-1]["Close"]) - entry_price) / entry_price)

    total_return = np.prod([1 + item for item in returns]) - 1 if returns else 0
    win_rate = sum(item > 0 for item in returns) / len(returns) if returns else 0
    buy_hold = (float(data.iloc[-1]["Close"]) - float(data.iloc[0]["Close"])) / float(data.iloc[0]["Close"])

    return {
        "trades": len(returns),
        "strategy_return_pct": total_return * 100,
        "buy_hold_return_pct": buy_hold * 100,
        "win_rate_pct": win_rate * 100,
    }


def parse_tickers(raw_tickers: str) -> list[str]:
    tickers = []
    for item in raw_tickers.replace("\n", ",").split(","):
        ticker = item.strip().upper()
        if ticker and ticker not in tickers:
            tickers.append(ticker)
    return tickers


def scan_watchlist(
    tickers: list[str],
    period: str,
    interval: str,
    fast_ema: int,
    slow_ema: int,
    rsi_window: int,
    sma_short: int,
    sma_long: int,
    bollinger_window: int,
) -> pd.DataFrame:
    rows = []
    for ticker in tickers:
        data = fetch_stock_data(ticker, period, interval)
        if data.empty:
            rows.append(
                {
                    "Ticker": ticker,
                    "Signal": "NO DATA",
                    "Forecast": "n/a",
                    "Close": None,
                    "RSI": None,
                    "MACD": None,
                    "SMA Short": None,
                    "SMA Long": None,
                    "BB Upper": None,
                    "BB Lower": None,
                    "Score": None,
                    "Confidence %": None,
                    "Risk Score": None,
                    "Risk Level": "n/a",
                    "5-Day Forecast": "n/a",
                    "Strategy Return %": None,
                    "Buy & Hold Return %": None,
                    "Win Rate %": None,
                    "Trades": None,
                    "Latest Candle": None,
                    "Justification": "Yahoo Finance returned no data for this ticker.",
                    "Risk Factors": "data unavailable",
                }
            )
            continue

        enriched = add_indicators(data, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window)
        summary = summarize_signal(ticker, enriched)
        ticker_risk = risk_agent(summary, enriched)
        ticker_forecast = forecast_agent(summary, technical_agent(summary), {"sentiment": "Neutral", "ranked_news": []}, ticker_risk)
        rows.append(
            {
                "Ticker": summary.ticker,
                "Signal": summary.latest_signal,
                "Forecast": summary.forecast_direction,
                "Close": round(summary.latest_close, 2),
                "RSI": round(summary.rsi, 2) if not np.isnan(summary.rsi) else None,
                "MACD": round(summary.macd, 3) if not np.isnan(summary.macd) else None,
                "MACD Signal": round(summary.macd_signal, 3) if not np.isnan(summary.macd_signal) else None,
                "SMA Short": round(summary.sma_short, 2) if not np.isnan(summary.sma_short) else None,
                "SMA Long": round(summary.sma_long, 2) if not np.isnan(summary.sma_long) else None,
                "BB Upper": round(summary.bollinger_upper, 2) if not np.isnan(summary.bollinger_upper) else None,
                "BB Lower": round(summary.bollinger_lower, 2) if not np.isnan(summary.bollinger_lower) else None,
                "Score": summary.analyst_score,
                "Confidence %": ticker_forecast["confidence"],
                "Risk Score": ticker_risk["risk_score"],
                "Risk Level": ticker_risk["risk_level"],
                "5-Day Forecast": ticker_forecast["next_5_day_direction"],
                "Strategy Return %": round(summary.strategy_return_pct, 2),
                "Buy & Hold Return %": round(summary.buy_hold_return_pct, 2),
                "Win Rate %": round(summary.win_rate_pct, 2),
                "Trades": summary.trades,
                "Latest Candle": summary.latest_date.strftime("%Y-%m-%d"),
                "Justification": summary.latest_reason,
                "Risk Factors": summary.risk_factors,
            }
        )

    if not rows:
        return pd.DataFrame()

    signal_rank = {"BUY": 0, "SELL": 1, "HOLD": 2, "NO DATA": 3}
    scan = pd.DataFrame(rows)
    scan["_rank"] = scan["Signal"].map(signal_rank).fillna(9)
    return scan.sort_values(["_rank", "Score"], ascending=[True, False]).drop(columns=["_rank"])


def telegram_is_configured(token: str, chat_id: str) -> bool:
    return bool(token and chat_id)


def send_telegram_message(message: str, token: str, chat_id: str) -> tuple[bool, str]:
    if not token or not chat_id:
        return False, "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID first."

    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": message},
        timeout=15,
    )

    if response.ok:
        return True, "Telegram notification sent."
    return False, f"Telegram error {response.status_code}: {response.text}"


def format_single_signal_message(summary: SignalSummary, analyst_report: str = "") -> str:
    report = f"\n\nAnalyst view:\n{analyst_report}" if analyst_report else ""
    return (
        f"{summary.ticker} signal: {summary.latest_signal}\n"
        f"Forecast: {summary.forecast_direction}\n"
        f"Date: {summary.latest_date.strftime('%Y-%m-%d %H:%M')}\n"
        f"Close: {summary.latest_close:.2f}\n"
        f"RSI: {summary.rsi:.2f} | MACD: {summary.macd:.3f} / {summary.macd_signal:.3f}\n"
        f"SMA: {summary.sma_short:.2f} / {summary.sma_long:.2f}\n"
        f"Bollinger: {summary.bollinger_lower:.2f} - {summary.bollinger_upper:.2f}\n"
        f"Strategy return: {summary.strategy_return_pct:.2f}%\n"
        f"Reason: {summary.latest_reason}\n"
        f"Risks: {summary.risk_factors}"
        f"{report}\n\nResearch signal only, not financial advice."
    )


def format_scan_message(scan: pd.DataFrame, title: str = "Daily stock analyst update") -> str:
    if scan.empty:
        return f"{title}: no rows found.\n\nResearch signal only, not financial advice."

    actionable = scan[scan["Signal"].isin(["BUY", "SELL"])]
    source = actionable if not actionable.empty else scan.head(8)
    lines = [title]
    for _, row in source.head(12).iterrows():
        lines.append(
            f"{row['Ticker']}: {row['Signal']} | Forecast {row.get('Forecast', 'n/a')} | "
            f"Confidence {row.get('Confidence %', 'n/a')}% | Risk {row.get('Risk Level', 'n/a')} | "
            f"Close {row.get('Close', 'n/a')} | RSI {row.get('RSI', 'n/a')} | "
            f"MACD {row.get('MACD', 'n/a')} | Score {row.get('Score', 'n/a')}"
        )
    lines.append("")
    lines.append("Research signal only, not financial advice.")
    return "\n".join(lines)


def format_news_message(title: str, news_items: list[dict], limit: int = 8) -> str:
    if not news_items:
        return f"{title}\nNo news items available.\n\nResearch signal only, not financial advice."
    lines = [title]
    for item in news_items[:limit]:
        lines.append(
            f"- {item.get('title', 'Untitled')} | Sentiment: {item.get('sentiment', 'n/a')} | "
            f"Impact: {item.get('impact', 'n/a')} | Importance: {item.get('importance_score', 'n/a')}/5"
        )
    lines.append("")
    lines.append("Research signal only, not financial advice.")
    return "\n".join(lines)


def format_combined_market_message(stock_scan: pd.DataFrame, crypto_scan: pd.DataFrame, stock_news: list[dict], crypto_news: list[dict]) -> str:
    return "\n\n".join(
        [
            format_scan_message(stock_scan, "Daily stock analyst update"),
            format_scan_message(crypto_scan, "Daily crypto analyst update"),
            format_news_message("Top stock/business news", stock_news, limit=5),
            format_news_message("Top crypto news", crypto_news, limit=5),
        ]
    )


def build_llm_payload(summary: SignalSummary, ticker_news: list[dict], market_news: list[dict]) -> dict:
    return {
        "ticker": summary.ticker,
        "decision": summary.latest_signal,
        "forecast_direction": summary.forecast_direction,
        "technical_indicators": {
            "close": summary.latest_close,
            "rsi": summary.rsi,
            "macd": summary.macd,
            "macd_signal": summary.macd_signal,
            "sma_short": summary.sma_short,
            "sma_long": summary.sma_long,
            "bollinger_upper": summary.bollinger_upper,
            "bollinger_middle": summary.bollinger_middle,
            "bollinger_lower": summary.bollinger_lower,
            "analyst_score": summary.analyst_score,
        },
        "technical_reason": summary.latest_reason,
        "risk_factors": summary.risk_factors,
        "business_news": ticker_news[:5],
        "world_market_news": market_news[:5],
    }


def generate_analyst_report(summary: SignalSummary, ticker_news: list[dict], market_news: list[dict]) -> str:
    payload = build_llm_payload(summary, ticker_news, market_news)
    llm_key = os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")
    base_url = os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    model = os.getenv("LLM_MODEL", "gpt-4o-mini")

    if llm_key:
        try:
            response = requests.post(
                f"{base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {llm_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "temperature": 0.2,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are a careful stock-market analyst. Produce concise research, not financial advice. "
                                "Explain buy/sell/hold using technical indicators, business news, world news, risk factors, "
                                "and a short forecast direction."
                            ),
                        },
                        {
                            "role": "user",
                            "content": "Create a daily analyst breakdown from this JSON:\n" + json.dumps(payload, default=str),
                        },
                    ],
                },
                timeout=25,
            )
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"].strip()
        except Exception as exc:
            return f"LLM request failed, using local analyst fallback. Error: {exc}\n\n" + local_analyst_report(payload)

    return local_analyst_report(payload)


def local_analyst_report(payload: dict) -> str:
    tech = payload["technical_indicators"]
    news = payload["business_news"]
    market = payload["world_market_news"]
    bullish_news = sum(1 for item in news if item.get("sentiment") in ["Bullish", "Somewhat-Bullish"])
    bearish_news = sum(1 for item in news if item.get("sentiment") in ["Bearish", "Somewhat-Bearish"])
    top_news = news[0]["title"] if news else "No fresh ticker-specific headline was available."
    top_macro = market[0]["title"] if market else "No fresh broad market headline was available."

    return (
        f"Decision: {payload['decision']} ({payload['forecast_direction']}).\n"
        f"Technical view: RSI {tech['rsi']:.2f}, MACD {tech['macd']:.3f} vs signal {tech['macd_signal']:.3f}, "
        f"short/long SMA {tech['sma_short']:.2f}/{tech['sma_long']:.2f}, and Bollinger range "
        f"{tech['bollinger_lower']:.2f}-{tech['bollinger_upper']:.2f}. The combined analyst score is {tech['analyst_score']}.\n"
        f"Justification: {payload['technical_reason']}.\n"
        f"News view: {bullish_news} bullish and {bearish_news} bearish ticker headlines detected. Key business headline: {top_news}\n"
        f"World/news risk: {top_macro}\n"
        f"Risk factors: {payload['risk_factors']}. This is a research forecast, not financial advice."
    )


def render_news_table(title: str, items: list[dict], empty_message: str) -> None:
    st.subheader(title)
    if not items:
        st.caption(empty_message)
        return
    display = pd.DataFrame(items)
    columns = [col for col in ["published", "source", "title", "event_type", "importance_score", "sentiment", "impact", "influential_figure", "url"] if col in display.columns]
    st.dataframe(display[columns], use_container_width=True, hide_index=True)


def apply_ui_design() -> None:
    st.markdown(
        """
        <style>
        :root {
            --bg: #020914;
            --panel: #07111f;
            --panel-2: #0a1526;
            --border: #15243a;
            --text: #d8e2ef;
            --muted: #7f8da3;
            --green: #22c55e;
            --red: #ef4444;
            --blue: #2563eb;
            --amber: #f59e0b;
            --purple: #8b5cf6;
        }
        .stApp { background: radial-gradient(circle at top right, #0c1728 0%, var(--bg) 38%, #010711 100%); color: var(--text); }
        section[data-testid="stSidebar"] { background: #030b16; border-right: 1px solid var(--border); }
        section[data-testid="stSidebar"] [data-testid="stMarkdownContainer"] p,
        section[data-testid="stSidebar"] label,
        section[data-testid="stSidebar"] span { color: var(--text); }
        .block-container { padding-top: 1.1rem; max-width: 1500px; }
        h1, h2, h3 { color: #f7fbff !important; letter-spacing: -0.03em; }
        [data-testid="stMetric"] {
            background: linear-gradient(180deg, rgba(10,21,38,.96), rgba(6,15,29,.96));
            border: 1px solid var(--border); border-radius: 16px; padding: 14px 16px;
            box-shadow: 0 18px 50px rgba(0,0,0,.22);
        }
        [data-testid="stMetricLabel"] { color: var(--muted) !important; }
        [data-testid="stMetricValue"] { color: #f8fafc !important; font-weight: 800; }
        [data-testid="stMetricDelta"] { color: var(--green) !important; }
        div[data-testid="stDataFrame"] { border: 1px solid var(--border); border-radius: 16px; overflow: hidden; }
        div[data-testid="stTabs"] button { color: var(--muted); }
        div[data-testid="stTabs"] button[aria-selected="true"] { color: #fff; background: #0e1b2f; border-radius: 10px; }
        .stButton > button {
            border-radius: 12px; border: 1px solid #1f3d70; background: linear-gradient(90deg, #1d4ed8, #2563eb);
            color: white; font-weight: 700; box-shadow: 0 12px 30px rgba(37,99,235,.24);
        }
        .stTextInput input, .stTextArea textarea, .stSelectbox [data-baseweb="select"] > div {
            background: #06101f !important; color: #e5edf8 !important; border-color: var(--border) !important; border-radius: 12px !important;
        }
        .dash-card {
            background: linear-gradient(180deg, rgba(10,21,38,.96), rgba(6,15,29,.96));
            border: 1px solid var(--border); border-radius: 18px; padding: 16px 18px;
            box-shadow: 0 18px 50px rgba(0,0,0,.24); min-height: 100%;
        }
        div[role="radiogroup"] label {
            background: transparent; border-radius: 12px; padding: 8px 10px; margin: 3px 0;
            color: #a9b7cb; transition: .15s ease; border: 1px solid transparent;
        }
        div[role="radiogroup"] label:hover { background: #0a1526; border-color: var(--border); }
        div[role="radiogroup"] label:has(input:checked) {
            background: linear-gradient(90deg, #1d4ed8, #274cff); color: #fff; font-weight: 800;
            box-shadow: 0 12px 30px rgba(37,99,235,.22);
        }
        .logo { display:flex; align-items:center; gap:10px; margin: 6px 0 22px; }
        .logo-mark { width: 34px; height: 34px; border-radius: 10px; background: linear-gradient(135deg,#2563eb,#22c55e); display:grid; place-items:center; color:white; font-weight:900; }
        .tiny { color: var(--muted); font-size: 12px; }
        .price { font-size: 42px; line-height: 1; font-weight: 900; color: #f8fafc; }
        .green { color: var(--green); }
        .red { color: var(--red); }
        .amber { color: var(--amber); }
        .blue { color: #60a5fa; }
        .pill { display:inline-block; padding: 3px 8px; border-radius: 999px; font-size: 11px; background:#102037; color:#94a3b8; margin-right: 6px; }
        .signal-ring {
            width: 142px; height: 142px; margin: 6px auto 12px; border-radius: 50%;
            display:grid; place-items:center;
            background: conic-gradient(var(--green) 0 72%, #facc15 72% 84%, var(--red) 84% 100%);
            position: relative;
        }
        .signal-ring:after { content:""; position:absolute; inset:15px; background:#07111f; border-radius:50%; }
        .signal-ring span { position:relative; z-index:1; font-size:26px; font-weight:900; }
        .news-item, .watch-row, .market-row { display:flex; align-items:center; justify-content:space-between; gap:12px; padding:8px 0; border-bottom: 1px solid rgba(21,36,58,.65); }
        .news-item:last-child, .watch-row:last-child, .market-row:last-child { border-bottom: 0; }
        .spark { color: var(--green); font-family: monospace; letter-spacing: -2px; }
        .avatar { width:34px; height:34px; border-radius:50%; background:linear-gradient(135deg,#f97316,#f9a8d4); display:inline-grid; place-items:center; color:white; font-weight:800; }
        .premium { background: linear-gradient(180deg, #111a31, #07111f); border:1px solid #1e3354; border-radius:16px; padding:14px; margin-top: 20px; }
        .chat-shell { background: linear-gradient(180deg,#07111f,#050d19); border:1px solid var(--border); border-radius:18px; padding:16px; min-height:420px; }
        .chat-msg { display:flex; gap:10px; margin:12px 0; align-items:flex-start; }
        .chat-msg.user { justify-content:flex-end; }
        .chat-bubble { max-width:78%; padding:11px 14px; border-radius:16px; line-height:1.45; border:1px solid #1b2d49; }
        .chat-msg.assistant .chat-bubble { background:#0b1728; color:#d8e2ef; border-top-left-radius:4px; }
        .chat-msg.user .chat-bubble { background:linear-gradient(90deg,#1d4ed8,#2563eb); color:white; border-top-right-radius:4px; }
        .chat-avatar { width:30px; height:30px; border-radius:50%; display:grid; place-items:center; font-weight:900; background:#12213a; color:#8ec5ff; flex:0 0 auto; }
        .chat-msg.user .chat-avatar { background:#1d4ed8; color:#fff; order:2; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def card_html(content: str) -> None:
    st.markdown(f'<div class="dash-card">{content}</div>', unsafe_allow_html=True)


def fmt_money(value) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    return f"{float(value):,.2f}"


def fmt_pct(value) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    return f"{float(value):+.2f}%"


def signal_color(signal: str) -> str:
    return "green" if signal == "BUY" else "red" if signal == "SELL" else "amber"


def render_sidebar_nav() -> str:
    st.markdown(
        """
        <div class="logo">
          <div class="logo-mark">↗</div>
          <div><div style="font-weight:900;color:#f8fafc;">Stock Signal</div><div class="tiny" style="letter-spacing:.18em;">DASHBOARD</div></div>
        </div>
        """,
        unsafe_allow_html=True,
    )
    nav_options = [
        "Dashboard",
        "Stocks",
        "Crypto",
        "Watchlists",
        "Market Scanner",
        "Signals",
        "Portfolio",
        "Trading",
        "Backtesting",
        "News & Insights",
        "Calendar",
        "Alerts",
        "Reports",
        "AI Chat",
        "Settings",
    ]
    requested_page = st.session_state.pop("requested_page", None)
    if requested_page in nav_options:
        st.session_state["nav_page"] = requested_page
    if st.session_state.get("nav_page") not in nav_options:
        st.session_state["nav_page"] = "Dashboard"
    page = st.radio(
        "Navigation",
        nav_options,
        key="nav_page",
        label_visibility="collapsed",
    )
    st.markdown(
        """
        <div class="premium"><b>👑 Premium Plan</b><br><span class="tiny">Unlock advanced AI analysis, backtesting and reports.</span></div>
        <div class="dash-card" style="margin-top:14px;padding:12px;">
          <div class="tiny">Market Status</div><b class="green">● Live</b><br>
          <span class="tiny">Secrets are loaded from environment only.</span>
        </div>
        """,
        unsafe_allow_html=True,
    )
    return page

def render_top_market_strip(scan: pd.DataFrame) -> None:
    top_rows = scan.head(6).to_dict("records")
    cols = st.columns(len(top_rows) if top_rows else 1)
    for col, row in zip(cols, top_rows):
        color = signal_color(row.get("Signal", "HOLD"))
        delta = row.get("Strategy Return %")
        col.markdown(
            f"""
            <div class="dash-card" style="padding:12px 14px; min-height:90px;">
              <div class="tiny">{escape(str(row.get('Ticker', '')))}</div>
              <div style="font-weight:900; color:#f8fafc;">{fmt_money(row.get('Close'))}</div>
              <div class="{color}">{fmt_pct(delta)}</div>
              <div class="spark">▁▂▃▅▂▆▇</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def render_price_card(summary: SignalSummary) -> None:
    color = signal_color(summary.latest_signal)
    card_html(
        f"""
        <div style="display:flex; align-items:center; gap:12px; margin-bottom:14px;">
          <div style="width:46px;height:46px;border-radius:14px;background:#111827;display:grid;place-items:center;font-size:28px;">◆</div>
          <div><h2 style="margin:0;">{escape(summary.ticker)} ☆</h2><div class="tiny">Selected equity · Analyst mode</div></div>
        </div>
        <div class="price">{fmt_money(summary.latest_close)} <span class="tiny">USD</span></div>
        <div class="{color}" style="font-size:18px;margin:8px 0;">{escape(summary.latest_signal)} · {escape(summary.forecast_direction)}</div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:22px;">
          <div><div class="tiny">RSI</div><b>{summary.rsi:.2f}</b></div>
          <div><div class="tiny">MACD</div><b>{summary.macd:.3f}</b></div>
          <div><div class="tiny">Short SMA</div><b>{summary.sma_short:.2f}</b></div>
          <div><div class="tiny">Volume Risk</div><b>{escape(summary.risk_factors[:28])}</b></div>
        </div>
        <div class="tiny" style="margin-top:22px;">Last Updated: {summary.latest_date.strftime('%Y-%m-%d')} · <span class="green">● LIVE</span></div>
        """
    )


def render_signal_summary_card(summary: SignalSummary) -> None:
    color = signal_color(summary.latest_signal)
    confidence = min(95, max(40, 50 + abs(summary.analyst_score) * 8))
    card_html(
        f"""
        <div style="display:flex;justify-content:space-between;align-items:center;"><b>AI Signal Summary</b><span class="tiny">ⓘ</span></div>
        <div class="signal-ring"><span class="{color}">{escape(summary.latest_signal)}</span></div>
        <div style="text-align:center;margin-top:-4px;"><b class="{color}">{escape(summary.forecast_direction)}</b></div>
        <div class="market-row"><span class="tiny">Confidence</span><b>{confidence}%</b></div>
        <div class="market-row"><span class="tiny">Trend</span><b class="{color}">{escape(summary.forecast_direction)}</b></div>
        <div class="market-row"><span class="tiny">Momentum</span><b>{'Strong' if abs(summary.analyst_score) >= 3 else 'Moderate'}</b></div>
        <div class="market-row"><span class="tiny">Risk Level</span><b class="amber">Medium</b></div>
        <div style="margin-top:14px;"><a style="color:#60a5fa;text-decoration:none;">View Full Analysis →</a></div>
        """
    )


def render_watchlist_card(scan: pd.DataFrame) -> None:
    rows = []
    for _, row in scan.head(7).iterrows():
        color = signal_color(row.get("Signal", "HOLD"))
        rows.append(
            f"<div class='watch-row'><span><b>{escape(str(row['Ticker']))}</b><br><span class='tiny'>{escape(str(row.get('Forecast','')))}</span></span>"
            f"<span>{fmt_money(row.get('Close'))}</span><span class='{color}'>{escape(str(row.get('Signal')))}</span></div>"
        )
    card_html(f"<div style='display:flex;justify-content:space-between;'><b>Watchlist</b><span class='blue tiny'>View All</span></div>{''.join(rows)}")


def render_market_card(scan: pd.DataFrame) -> None:
    rows = []
    for _, row in scan.head(5).iterrows():
        color = signal_color(row.get("Signal", "HOLD"))
        rows.append(
            f"<div class='market-row'><span><b>{escape(str(row['Ticker']))}</b><br><span class='spark'>▁▃▄▂▅▇</span></span>"
            f"<span>{fmt_money(row.get('Close'))}</span><span class='{color}'>{fmt_pct(row.get('Strategy Return %'))}</span></div>"
        )
    card_html(f"<div style='display:flex;justify-content:space-between;'><b>Market Overview</b><span class='blue tiny'>View More</span></div>{''.join(rows)}")


def render_top_gainers_card(scan: pd.DataFrame) -> None:
    gainers = scan.sort_values("Strategy Return %", ascending=False, na_position="last").head(5)
    rows = []
    for _, row in gainers.iterrows():
        rows.append(
            f"<div class='market-row'><span><b>{escape(str(row['Ticker']))}</b><br><span class='tiny'>{escape(str(row.get('Forecast','')))}</span></span>"
            f"<span class='green'>{fmt_pct(row.get('Strategy Return %'))}</span></div>"
        )
    card_html(f"<div style='display:flex;justify-content:space-between;'><b>Top Gainers</b><span class='blue tiny'>View All</span></div>{''.join(rows)}")


def render_news_card(items: list[dict]) -> None:
    rows = []
    for item in items[:4]:
        title = escape(str(item.get("title", "Untitled")))
        source = escape(str(item.get("source", "News")))
        rows.append(f"<div class='news-item'><div><b>{title[:74]}</b><br><span class='tiny'>{source}</span></div></div>")
    if not rows:
        rows.append("<div class='tiny'>No news returned yet.</div>")
    card_html(f"<div style='display:flex;justify-content:space-between;'><b>Latest News</b><span class='blue tiny'>View All</span></div>{''.join(rows)}")



def render_header(page: str, tickers: list[str]) -> str:
    top_left, top_mid, top_right = st.columns([1.7, 4, 1.7])
    with top_left:
        st.markdown(
            f"<h2 style='margin:0;'>{escape(page)}</h2><div class='tiny'>Market is open · AI analyst active</div>",
            unsafe_allow_html=True,
        )
    with top_mid:
        search = st.text_input(
            "Search ticker, company or keyword",
            value="",
            label_visibility="collapsed",
            placeholder="Search ticker, company or keyword...",
        )
    with top_right:
        st.markdown(
            "<div style='text-align:right;'><span class='avatar'>JT</span> <b>Joseph</b><br><span class='tiny'>Research Mode</span></div>",
            unsafe_allow_html=True,
        )
    if search.strip().upper() in tickers:
        return search.strip().upper()
    return tickers[0]


def render_dashboard_page(scan: pd.DataFrame, enriched: pd.DataFrame, summary: SignalSummary, stats: dict, yahoo_news: list[dict], combined_market_news: list[dict], analyst_report: str, period: str) -> None:
    render_top_market_strip(scan)
    left, center, right = st.columns([1.15, 3.1, 1.25])
    with left:
        render_price_card(summary)
    with center:
        st.plotly_chart(build_chart(enriched, summary.ticker), use_container_width=True)
    with right:
        render_signal_summary_card(summary)
        st.caption("Paper Trading — Simulated Money")
        if st.button("Paper Trade", use_container_width=True):
            try:
                asset_type = "crypto" if is_crypto_ticker(summary.ticker) else "stock"
                quote, _, _ = get_latest_trade_quote(summary.ticker, asset_type)
                st.session_state.paper_trade_symbol = summary.ticker
                st.session_state.paper_trade_signal_snapshot = build_signal_snapshot_payload(summary, enriched, quote.price)
                st.session_state.requested_page = "Trading"
                st.rerun()
            except PaperTradingError as exc:
                st.warning(f"Cannot create paper trade yet: {exc}")

    c1, c2, c3, c4 = st.columns([1.3, 1.35, 1.15, 1.2])
    with c1:
        render_watchlist_card(scan)
    with c2:
        render_market_card(scan)
    with c3:
        render_top_gainers_card(scan)
    with c4:
        render_news_card(yahoo_news or combined_market_news)

    insight_col, backtest_col, earnings_col = st.columns([2.2, 1.25, 1.05])
    with insight_col:
        card_html(
            f"""
            <div style='display:flex;gap:12px;align-items:start;'>
              <div style='width:34px;height:34px;border-radius:10px;background:#4f46e5;display:grid;place-items:center;'>✦</div>
              <div><b>AI Analyst Insight</b><br><span class='tiny'>{escape(analyst_report[:520])}</span></div>
            </div>
            """
        )
    with backtest_col:
        card_html(
            f"""
            <b>Backtest Performance ({period})</b>
            <div style='display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:18px;'>
              <div><span class='tiny'>Total Return</span><br><b class='green'>{stats['strategy_return_pct']:+.2f}%</b></div>
              <div><span class='tiny'>Win Rate</span><br><b class='green'>{stats['win_rate_pct']:.1f}%</b></div>
              <div><span class='tiny'>Trades</span><br><b>{stats['trades']}</b></div>
              <div><span class='tiny'>Buy & Hold</span><br><b>{stats['buy_hold_return_pct']:+.2f}%</b></div>
            </div>
            """
        )
    with earnings_col:
        card_html(
            f"""
            <b>Next Earnings</b><br><br>
            <div style='display:flex;gap:12px;align-items:center;'>
              <div style='font-size:28px;'>◆</div>
              <div><b>{escape(summary.ticker)}</b><br><span class='tiny'>Date unavailable<br>Check company calendar</span></div>
            </div>
            """
        )


def render_signal_metrics(scan: pd.DataFrame) -> None:
    buy_count = int((scan["Signal"] == "BUY").sum())
    sell_count = int((scan["Signal"] == "SELL").sum())
    hold_count = int((scan["Signal"] == "HOLD").sum())
    col_buy, col_sell, col_hold, col_total = st.columns(4)
    col_buy.metric("Buy Signals", buy_count)
    col_sell.metric("Sell Signals", sell_count)
    col_hold.metric("Hold", hold_count)
    col_total.metric("Tracked", len(scan))


def render_indicator_snapshot(summary: SignalSummary) -> None:
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "Ticker": summary.ticker,
                    "Date": summary.latest_date.strftime("%Y-%m-%d"),
                    "RSI": round(summary.rsi, 2),
                    "MACD": round(summary.macd, 3),
                    "MACD Signal": round(summary.macd_signal, 3),
                    "Short SMA": round(summary.sma_short, 2),
                    "Long SMA": round(summary.sma_long, 2),
                    "Bollinger Upper": round(summary.bollinger_upper, 2),
                    "Bollinger Middle": round(summary.bollinger_middle, 2),
                    "Bollinger Lower": round(summary.bollinger_lower, 2),
                    "Signal": summary.latest_signal,
                    "Forecast Direction": summary.forecast_direction,
                    "Justification": summary.latest_reason,
                    "Risk Factors": summary.risk_factors,
                }
            ]
        ),
        use_container_width=True,
        hide_index=True,
    )


def get_latest_trade_quote(symbol: str, asset_type: str | None = None):
    """Return the validated price quote used for paper-trade display and execution."""
    normalized_symbol, normalized_type = normalize_symbol(symbol, asset_type)
    quote = get_latest_price(normalized_symbol, fetch_stock_data)
    return quote, normalized_symbol, normalized_type


def _clean_optional_number(value):
    return None if pd.isna(value) else float(value)


def build_signal_snapshot_payload(summary: SignalSummary, enriched: pd.DataFrame, quote_price: Decimal | float | str | None = None) -> dict:
    latest = enriched.iloc[-1] if enriched is not None and not enriched.empty else pd.Series(dtype="object")
    return {
        "symbol": summary.ticker,
        "asset_type": "crypto" if is_crypto_ticker(summary.ticker) else "stock",
        "signal_type": summary.latest_signal,
        "signal_confidence": confidence_score(summary),
        "signal_price": str(quote_price if quote_price is not None else summary.latest_close),
        "technicals": {
            "signal_reason": summary.latest_reason,
            "forecast_direction": summary.forecast_direction,
            "analyst_score": summary.analyst_score,
            "rsi": _clean_optional_number(summary.rsi),
            "macd": _clean_optional_number(summary.macd),
            "macd_signal": _clean_optional_number(summary.macd_signal),
            "macd_histogram": _clean_optional_number(latest.get("Macd Histogram")),
            "sma_short": _clean_optional_number(summary.sma_short),
            "sma_long": _clean_optional_number(summary.sma_long),
            "bollinger_upper": _clean_optional_number(summary.bollinger_upper),
            "bollinger_middle": _clean_optional_number(summary.bollinger_middle),
            "bollinger_lower": _clean_optional_number(summary.bollinger_lower),
            "atr": _clean_optional_number(latest.get("Atr")),
            "atr_pct": _clean_optional_number(latest.get("Atr Pct")),
            "adx": _clean_optional_number(latest.get("Adx")),
        },
    }


def render_signal_performance_section(paper_user_id: str) -> None:
    st.markdown("#### SIGNAL PERFORMANCE")
    st.caption("Historical paper-trading and signal performance do not guarantee future results. For educational purposes only; not financial advice.")
    try:
        update_pending_signal_performance(paper_user_id, fetch_stock_data, limit=25)
    except Exception as exc:
        st.warning(f"Could not refresh pending signal evaluations: {exc}")

    horizon = st.selectbox("Evaluation horizon", [1, 3, 7, 14, 30], index=2, format_func=lambda x: f"{x} Day{'s' if x != 1 else ''}")
    f1, f2, f3 = st.columns(3)
    with f1:
        symbol_filter = st.text_input("Signal symbol", value="", key="signal_perf_symbol")
    with f2:
        asset_filter = st.selectbox("Signal asset type", ["ALL", "stock", "crypto"], key="signal_perf_asset")
    with f3:
        signal_filter = st.selectbox("Signal type", ["ALL", "BUY", "SELL", "HOLD"], key="signal_perf_type")

    summary_perf = summarize_signal_performance(paper_user_id, horizon, symbol_filter or None, asset_filter)
    records = summary_perf["records"]
    if signal_filter != "ALL":
        records = [r for r in records if r["signal_type"] == signal_filter]

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Signals Evaluated", len(records))
    m2.metric("BUY Signals", sum(1 for r in records if r["signal_type"] == "BUY"))
    m3.metric("SELL Signals", sum(1 for r in records if r["signal_type"] == "SELL"))
    avg_return = sum((float(r["return_percentage"]) for r in records), 0.0) / len(records) if records else 0.0
    m4.metric("Average Return After Signal", f"{avg_return:+.2f}%")
    directional = [r for r in records if r["direction_success"] is not None]
    success_rate = None if not directional else sum(int(r["direction_success"]) for r in directional) / len(directional) * 100
    m5.metric("Signal Direction Success Rate", "N/A" if success_rate is None else f"{success_rate:.1f}%")

    st.markdown(f"##### {horizon}-Day Signal Performance by Type")
    st.dataframe(pd.DataFrame(summary_perf["by_type"]), use_container_width=True, hide_index=True)

    if records:
        chart_df = pd.DataFrame(records)
        chart_df["created_at"] = pd.to_datetime(chart_df["created_at"])
        st.bar_chart(chart_df.groupby("signal_type")["return_percentage"].mean())
        confidence_rows = confidence_buckets(paper_user_id, horizon)
        if any(row["Signals"] for row in confidence_rows):
            st.markdown("##### Confidence Calibration")
            st.dataframe(pd.DataFrame(confidence_rows), use_container_width=True, hide_index=True)
    else:
        st.info("No evaluated signals for this filter/horizon yet. Recent signals remain pending until enough future market data exists.")

    st.markdown("##### Signal History")
    history = get_signal_history(paper_user_id, symbol_filter or None, asset_filter, signal_filter, None)
    if history:
        display_cols = [
            "created_at", "symbol", "asset_type", "signal_type", "signal_confidence", "signal_price",
            "return_1d", "return_7d", "return_30d", "direction_success_7d", "linked_transaction_id",
        ]
        st.dataframe(pd.DataFrame(history)[display_cols], use_container_width=True, hide_index=True)
    else:
        st.info("No signal snapshots found yet. Use Create Paper Trade from an analysis signal, then confirm a simulated order.")


def render_paper_trading_page(
    paper_user_id: str,
    tickers: list[str],
    crypto_tickers: list[str],
    selected_ticker: str,
    summary: SignalSummary,
    enriched: pd.DataFrame,
) -> None:
    st.markdown("### TRADING")
    st.markdown("#### Paper Trading — Simulated Funds")
    st.caption("Practice buying and selling stocks and cryptocurrencies using virtual money. No real trades are executed.")
    st.caption("This simulator is for educational purposes only. Trades use virtual funds and do not constitute financial advice or real market transactions.")

    create_paper_account(paper_user_id, DEFAULT_STARTING_BALANCE)
    portfolio = calculate_portfolio_value(paper_user_id, fetch_stock_data)
    record_portfolio_snapshot(paper_user_id, portfolio)

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Virtual Cash", f"${portfolio['cash']:,.2f}")
    c2.metric("Invested Value", f"${portfolio['invested_value']:,.2f}")
    c3.metric("Portfolio Value", f"${portfolio['total_value']:,.2f}")
    c4.metric("Total Return", f"{portfolio['total_return_pct']:+.2f}%", f"${portfolio['total_return']:,.2f}")
    c5.metric("Realized P/L", f"${portfolio['realized_profit_loss']:,.2f}")
    c6.metric("Unrealized P/L", f"${portfolio['unrealized_profit_loss']:,.2f}")

    for warning in portfolio["price_warnings"]:
        st.warning(warning)

    tabs = st.tabs(["Overview", "Trade", "Portfolio", "History", "Performance", "Signal Performance", "Reset"])

    with tabs[0]:
        st.markdown("#### Account Overview")
        account = portfolio["account"]
        st.write(f"Account created: **{account.get('created_at', 'n/a')}**")
        st.write(f"Starting balance: **${portfolio['starting_balance']:,.2f}**")
        st.markdown("#### Selected from Analysis")
        analysis_asset_type = "crypto" if is_crypto_ticker(summary.ticker) else "stock"
        try:
            analysis_quote, analysis_symbol, _ = get_latest_trade_quote(summary.ticker, analysis_asset_type)
            analysis_price_text = f"${analysis_quote.price:,.2f}"
            analysis_price_help = f"{analysis_quote.note} Timestamp: {analysis_quote.timestamp}"
        except PaperTradingError:
            analysis_symbol = summary.ticker
            analysis_price_text = None
            analysis_price_help = "Latest market price is currently unavailable."
        st.write(f"**{analysis_symbol}**")
        st.write(f"Signal: **{summary.latest_signal}**")
        st.write(f"Confidence: **{confidence_score(summary)}%**")
        if analysis_price_text:
            st.write(f"Current Price: **{analysis_price_text}**")
            st.caption(analysis_price_help)
        else:
            st.warning("Latest market price is currently unavailable.")
        if st.button(f"Create Paper Trade for {summary.ticker}", use_container_width=True):
            st.session_state.paper_trade_symbol = summary.ticker
            if analysis_price_text:
                st.session_state.paper_trade_signal_snapshot = build_signal_snapshot_payload(summary, enriched, analysis_quote.price)
            st.success(f"Loaded {summary.ticker} into the Trade tab. Open the Trade tab to confirm any simulated order.")

    with tabs[1]:
        st.markdown("#### Trade Ticket")
        universe = tickers + [ticker for ticker in crypto_tickers if ticker not in tickers]
        default_symbol = st.session_state.get("paper_trade_symbol", selected_ticker)
        if default_symbol not in universe:
            universe = [default_symbol] + universe
        trade_symbol = st.selectbox("Symbol", universe, index=universe.index(default_symbol), key="paper_symbol_select")
        guessed_type = "crypto" if is_crypto_ticker(trade_symbol) else "stock"
        asset_type = st.selectbox("Asset type", ["stock", "crypto"], index=1 if guessed_type == "crypto" else 0)
        side = st.radio("Transaction", ["BUY", "SELL"], horizontal=True)
        signal_payload = st.session_state.get("paper_trade_signal_snapshot")
        if signal_payload and signal_payload.get("symbol") == trade_symbol:
            st.info(
                f"Application Signal: {signal_payload['signal_type']} | "
                f"Confidence: {signal_payload.get('signal_confidence', 'N/A')}% | "
                f"Signal Price: ${Decimal(str(signal_payload['signal_price'])):,.2f}"
            )
        else:
            signal_payload = None
            st.caption("Trade Source: MANUAL")
        qty = st.number_input("Quantity", min_value=0.0, value=1.0, step=1.0 if asset_type == "stock" else 0.01, format="%.8f")
        quote = None
        normalized_symbol = trade_symbol
        normalized_type = asset_type
        try:
            quote, normalized_symbol, normalized_type = get_latest_trade_quote(trade_symbol, asset_type)
            estimated_value = quote.price * Decimal(str(qty))
            st.info(f"Latest available price for {normalized_symbol}: ${quote.price:,.2f}. {quote.note} Timestamp: {quote.timestamp}")
            st.write(f"Estimated order value: **${estimated_value:,.2f}**")
        except PaperTradingError as exc:
            st.warning(f"Latest market price is currently unavailable. {exc}")
        except Exception as exc:
            st.error(f"Could not retrieve trade price: {exc}")

        can_submit_trade = quote is not None and qty > 0
        if st.button(f"Confirm simulated {side}", type="primary", use_container_width=True, disabled=not can_submit_trade):
            try:
                refreshed_quote, normalized_symbol, normalized_type = get_latest_trade_quote(trade_symbol, asset_type)
                snapshot_id = None
                trade_source = "MANUAL"
                if signal_payload and signal_payload.get("symbol") == trade_symbol:
                    snapshot_id = create_signal_snapshot(
                        paper_user_id,
                        normalized_symbol,
                        normalized_type,
                        signal_payload["signal_type"],
                        signal_payload.get("signal_price") or refreshed_quote.price,
                        signal_payload.get("signal_confidence"),
                        signal_payload.get("technicals", {}),
                    )
                    trade_source = "SIGNAL"
                if side == "BUY":
                    result = execute_paper_buy(paper_user_id, normalized_symbol, normalized_type, qty, refreshed_quote.price, snapshot_id, trade_source)
                    st.success(f"BUY confirmed: {result['quantity']} {result['symbol']} @ ${result['price']} | Cost ${result['total_value']}")
                else:
                    result = execute_paper_sell(paper_user_id, normalized_symbol, normalized_type, qty, refreshed_quote.price, snapshot_id, trade_source)
                    st.success(f"SELL confirmed: {result['quantity']} {result['symbol']} @ ${result['price']} | Proceeds ${result['total_value']} | Realized P/L ${result['realized_profit_loss']}")
                if snapshot_id:
                    link_signal_to_transaction(snapshot_id, result["id"])
                    st.session_state.pop("paper_trade_signal_snapshot", None)
                st.rerun()
            except PaperTradingError as exc:
                st.warning(str(exc))
            except Exception as exc:
                st.error(f"Could not execute simulated trade: {exc}")

    with tabs[2]:
        st.markdown("#### Open Positions")
        positions_df = pd.DataFrame(portfolio["positions"])
        if positions_df.empty:
            st.info("No open paper positions yet.")
        else:
            st.dataframe(positions_df, use_container_width=True, hide_index=True)

    with tabs[3]:
        st.markdown("#### Transaction History")
        h1, h2, h3 = st.columns(3)
        with h1:
            symbol_filter = st.text_input("Filter by symbol", value="")
        with h2:
            type_filter = st.selectbox("BUY/SELL", ["ALL", "BUY", "SELL"])
        with h3:
            asset_filter = st.selectbox("Asset type filter", ["ALL", "stock", "crypto"])
        history = get_transaction_history(paper_user_id, symbol_filter or None, type_filter, asset_filter)
        if history:
            st.dataframe(pd.DataFrame(history), use_container_width=True, hide_index=True)
        else:
            st.info("No transactions match the selected filters.")

    with tabs[4]:
        st.markdown("#### Portfolio Performance")
        st.write(f"Starting balance: **${portfolio['starting_balance']:,.2f}**")
        st.write(f"Current portfolio value: **${portfolio['total_value']:,.2f}**")
        st.write(f"Absolute gain/loss: **${portfolio['total_return']:,.2f}**")
        st.write(f"Percentage return: **{portfolio['total_return_pct']:+.2f}%**")
        snapshots = get_portfolio_snapshots(paper_user_id)
        if len(snapshots) >= 2:
            snap_df = pd.DataFrame(snapshots)
            snap_df["timestamp"] = pd.to_datetime(snap_df["timestamp"])
            snap_df["total_value"] = pd.to_numeric(snap_df["total_value"])
            fig = go.Figure()
            fig.add_trace(go.Scatter(x=snap_df["timestamp"], y=snap_df["total_value"], mode="lines+markers", name="Portfolio Value"))
            fig.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=10), yaxis_title="Value ($)")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Performance chart will appear after multiple snapshots are recorded.")

    with tabs[5]:
        render_signal_performance_section(paper_user_id)

    with tabs[6]:
        st.markdown("#### Reset Paper Portfolio")
        new_balance = st.number_input("Reset starting balance", min_value=1_000.0, value=float(DEFAULT_STARTING_BALANCE), step=1_000.0)
        confirmation = st.text_input("Type RESET PAPER PORTFOLIO to confirm")
        if st.button("Reset simulated account", type="secondary", use_container_width=True):
            if confirmation == "RESET PAPER PORTFOLIO":
                reset_paper_account(paper_user_id, new_balance)
                st.success("Paper portfolio reset. Watchlists, alerts, settings, and Telegram configuration were not changed.")
                st.rerun()
            else:
                st.warning("Reset cancelled. Confirmation text did not match.")


def main() -> None:
    load_env_file()
    apply_ui_design()

    with st.sidebar:
        page = render_sidebar_nav()
        with st.expander("Dashboard controls", expanded=False):
            raw_tickers = st.text_area("Stock Watchlist", value=", ".join(DEFAULT_WATCHLIST), height=90)
            raw_crypto_tickers = st.text_area("Crypto Watchlist", value=", ".join(DEFAULT_CRYPTO_WATCHLIST), height=90)
            period = st.selectbox("Stock Period", ["3mo", "6mo", "1y", "2y", "5y"], index=2)
            interval = st.selectbox("Stock Interval", ["1d", "1wk"], index=0)
            crypto_period = st.selectbox("Crypto Period", ["1mo", "3mo", "6mo", "1y", "2y"], index=2)
            crypto_interval = st.selectbox("Crypto Interval", ["1h", "4h", "1d", "1wk"], index=2)
            fast_ema = st.slider("Fast EMA", min_value=5, max_value=30, value=9)
            slow_ema = st.slider("Slow EMA", min_value=20, max_value=100, value=21)
            rsi_window = st.slider("RSI Window", min_value=7, max_value=30, value=14)
            sma_short = st.slider("Short SMA", min_value=10, max_value=100, value=20)
            sma_long = st.slider("Long SMA", min_value=30, max_value=250, value=50)
            bollinger_window = st.slider("Bollinger Window", min_value=10, max_value=60, value=20)
        with st.expander("Paper trading user", expanded=False):
            paper_user_id = st.text_input(
                "Paper account user ID",
                value=os.getenv("PAPER_TRADING_USER_ID", "local-demo-user"),
                help="Used only for simulated portfolio persistence. Telegram users still use their Telegram IDs.",
            ).strip() or "local-demo-user"

    alpha_vantage_key = os.getenv("ALPHA_VANTAGE_API_KEY", "")
    telegram_token = os.getenv("TELEGRAM_BOT_TOKEN", "")
    telegram_chat_id = os.getenv("TELEGRAM_CHAT_ID", "")

    tickers = parse_tickers(raw_tickers)
    crypto_tickers = parse_tickers(raw_crypto_tickers)
    if not tickers and not crypto_tickers:
        st.warning("Enter at least one stock or crypto ticker to start.")
        return

    header_tickers = tickers or crypto_tickers
    default_ticker = render_header(page, header_tickers)
    crypto_news = fetch_crypto_news()
    scan = scan_watchlist(tickers, period, interval, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window) if tickers else pd.DataFrame()
    crypto_scan = scan_crypto_watchlist(crypto_tickers, crypto_period, crypto_interval, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window, crypto_news) if crypto_tickers else pd.DataFrame()
    if scan.empty and crypto_scan.empty:
        st.error("No watchlist data returned. Check ticker lists, period, and interval.")
        return

    current_universe = crypto_tickers if page == "Crypto" and crypto_tickers else tickers or crypto_tickers
    if default_ticker not in current_universe:
        default_ticker = current_universe[0]
    selected_ticker = st.selectbox("Selected ticker", current_universe, index=current_universe.index(default_ticker), label_visibility="collapsed")
    selected_is_crypto = is_crypto_ticker(selected_ticker)
    active_period = crypto_period if selected_is_crypto else period
    active_interval = crypto_interval if selected_is_crypto else interval

    data = fetch_stock_data(selected_ticker, active_period, active_interval)
    if data.empty:
        st.error("No data returned for the selected ticker.")
        return

    enriched = add_indicators(data, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window)
    summary = summarize_signal(selected_ticker, enriched)
    stats = backtest(enriched)
    yahoo_news = crypto_news if selected_is_crypto else fetch_yahoo_ticker_news(selected_ticker)
    yahoo_market_news = fetch_yahoo_market_rss()
    alpha_news = fetch_alpha_vantage_news(alpha_vantage_key, selected_ticker, limit=20)
    combined_market_news = enrich_news_items(dedupe_news(alpha_news + yahoo_market_news + (crypto_news if selected_is_crypto else [])))
    ticker_news_ranked = enrich_news_items(yahoo_news)
    pipeline = run_ai_analyst_pipeline(summary, enriched, ticker_news_ranked + combined_market_news)
    analyst_report = generate_analyst_report(summary, ticker_news_ranked, combined_market_news)
    crypto_summary = None
    crypto_pipeline = None
    crypto_report = ""
    if crypto_tickers:
        crypto_focus = selected_ticker if selected_is_crypto else crypto_tickers[0]
        crypto_data = fetch_stock_data(crypto_focus, crypto_period, crypto_interval)
        if not crypto_data.empty:
            crypto_enriched = add_indicators(crypto_data, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window)
            crypto_summary = summarize_signal(crypto_focus, crypto_enriched)
            crypto_pipeline = run_ai_analyst_pipeline(crypto_summary, crypto_enriched, crypto_news)
            crypto_report = generate_analyst_report(crypto_summary, crypto_news, combined_market_news)

    if page == "Dashboard":
        render_dashboard_page(scan, enriched, summary, stats, ticker_news_ranked, combined_market_news, analyst_report, period)
        st.markdown("### Daily AI Briefing")
        card_html(escape(daily_market_briefing(scan, pipeline, combined_market_news)))
        p1, p2, p3, p4 = st.columns(4)
        p1.metric("AI Confidence", f"{pipeline['forecast']['confidence']}%")
        p2.metric("5-Day Forecast", pipeline['forecast']['next_5_day_direction'], f"{pipeline['forecast']['estimated_5_day_move_pct']}%")
        p3.metric("Market Regime", pipeline['regime']['regime'])
        p4.metric("Risk Level", pipeline['risk']['risk_level'], f"{pipeline['risk']['risk_score']}/100")
        st.markdown("### AI Decision Pipeline")
        st.dataframe(pd.DataFrame([pipeline['technical'], pipeline['news'], pipeline['risk'], pipeline['forecast']]), use_container_width=True, hide_index=True)
        d1, d2 = st.columns(2)
        with d1:
            st.markdown("### Stock Watchlist Signals")
            if not scan.empty:
                render_signal_metrics(scan)
                st.dataframe(scan, use_container_width=True, hide_index=True)
        with d2:
            st.markdown("### Crypto Watchlist Signals")
            if not crypto_scan.empty:
                st.dataframe(crypto_scan, use_container_width=True, hide_index=True)
                st.info(crypto_daily_report(crypto_scan, crypto_news))

    elif page == "Stocks":
        st.markdown("### Stock Dashboard")
        render_dashboard_page(scan, enriched, summary, stats, ticker_news_ranked, combined_market_news, analyst_report, active_period)
        st.dataframe(scan, use_container_width=True, hide_index=True)

    elif page == "Crypto":
        st.markdown("### Crypto Dashboard")
        st.info(crypto_daily_report(crypto_scan, crypto_news))
        if crypto_summary and crypto_pipeline:
            c1, c2, c3, c4 = st.columns(4)
            c1.metric("Crypto Signal", crypto_pipeline['forecast']['decision'])
            c2.metric("Confidence", f"{crypto_pipeline['forecast']['confidence']}%")
            c3.metric("5-Day Forecast", crypto_pipeline['forecast']['next_5_day_direction'], f"{crypto_pipeline['forecast']['estimated_5_day_move_pct']}%")
            c4.metric("Crypto Risk", crypto_pipeline['risk']['risk_level'], f"{crypto_pipeline['risk']['risk_score']}/100")
            card_html(f"<b>Crypto AI Analyst</b><br><br><span class='tiny'>{escape(crypto_report[:700])}</span>")
        if not crypto_scan.empty:
            render_top_market_strip(crypto_scan)
            st.dataframe(crypto_scan, use_container_width=True, hide_index=True)
        st.plotly_chart(build_chart(enriched, selected_ticker), use_container_width=True)
        render_news_table("Latest Crypto News", crypto_news, "No crypto news returned from free RSS sources.")

    elif page == "Watchlists":
        st.markdown("### Watchlists")
        tab_stock, tab_crypto = st.tabs(["Stocks", "Crypto"])
        with tab_stock:
            if not scan.empty:
                render_signal_metrics(scan)
                st.dataframe(scan, use_container_width=True, hide_index=True)
        with tab_crypto:
            if not crypto_scan.empty:
                st.dataframe(crypto_scan, use_container_width=True, hide_index=True)
        st.caption("Edit stock and crypto watchlists from Dashboard controls in the sidebar.")

    elif page == "Market Scanner":
        st.markdown("### Market Scanner")
        render_top_market_strip(scan)
        scanner_filter = st.selectbox("Filter by signal", ["ALL", "BUY", "SELL", "HOLD", "NO DATA"])
        combined_scan = pd.concat([scan.assign(**{"Asset Type": "Stock"}) if not scan.empty else scan, crypto_scan], ignore_index=True)
        filtered = combined_scan if scanner_filter == "ALL" else combined_scan[combined_scan["Signal"] == scanner_filter]
        st.dataframe(filtered, use_container_width=True, hide_index=True)

    elif page == "Signals":
        st.markdown("### Signals")
        signal_col, chart_col = st.columns([1, 2])
        with signal_col:
            render_signal_summary_card(summary)
            render_indicator_snapshot(summary)
        with chart_col:
            st.plotly_chart(build_chart(enriched, selected_ticker), use_container_width=True)
            st.plotly_chart(build_macd_chart(enriched), use_container_width=True)

    elif page == "Portfolio":
        st.markdown("### Portfolio Analyzer")
        portfolio = scan[scan["Signal"].isin(["BUY", "HOLD"])]
        profile = portfolio_analyzer(scan)
        p1, p2, p3 = st.columns(3)
        p1.metric("Portfolio Health", f"{profile['health_score']}/100")
        p2.metric("Tech/Comms Exposure", f"{profile['technology_exposure_pct']}%")
        p3.metric("Diversification", "Poor" if profile['technology_exposure_pct'] > 60 else "Moderate")
        st.dataframe(pd.DataFrame([profile['sector_breakdown']]).T.rename(columns={0: "Exposure %"}), use_container_width=True)
        st.dataframe(portfolio, use_container_width=True, hide_index=True)
        for rec in profile["recommendations"]:
            st.info(rec)
        st.caption("Research-only portfolio analyzer. It does not connect to a broker or place trades.")

    elif page == "Trading":
        render_paper_trading_page(paper_user_id, tickers, crypto_tickers, selected_ticker, summary, enriched)

    elif page == "Backtesting":
        st.markdown("### Backtesting & Historical Accuracy")
        closed_accuracy = stats['win_rate_pct']
        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Last Closed Signal Accuracy", f"{closed_accuracy:.1f}%")
        b2.metric("Trades", stats['trades'])
        b3.metric("Strategy Return", f"{stats['strategy_return_pct']:+.2f}%")
        b4.metric("Buy & Hold", f"{stats['buy_hold_return_pct']:+.2f}%")
        st.plotly_chart(build_chart(enriched, selected_ticker), use_container_width=True)
        st.dataframe(
            pd.DataFrame([stats]).rename(
                columns={
                    "trades": "Trades",
                    "strategy_return_pct": "Strategy Return %",
                    "buy_hold_return_pct": "Buy & Hold Return %",
                    "win_rate_pct": "Win Rate %",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )

    elif page == "News & Insights":
        st.markdown("### News & Insights")
        st.caption("Ticker news is fetched from Yahoo Finance via yfinance. Broad market/world news is fetched from Yahoo RSS. Alpha Vantage news is included automatically when ALPHA_VANTAGE_API_KEY is set in the environment.")
        render_news_table("Latest Yahoo Finance / Asset News", ticker_news_ranked, "No ticker news returned.")
        render_news_table("Latest Crypto News", crypto_news, "No crypto RSS news returned.")
        important_world = [item for item in combined_market_news if item.get("impact") in ["Macro / rates", "Geopolitical"]]
        influential = [item for item in combined_market_news if item.get("influential_figure")]
        render_news_table("Important World News Affecting Stock Prices", important_world or combined_market_news, "No world/market news returned.")
        render_news_table("Influential Figure News That Could Pivot Prices", influential, "No influential-figure headlines detected.")
        st.markdown("### Correlation Engine")
        for insight in correlation_insights(scan, combined_market_news):
            st.info(insight)

    elif page == "Calendar":
        st.markdown("### Calendar")
        rows = [
            {"Event": "Market scan", "When": "Every app refresh", "Impact": "Updates current watchlist signals"},
            {"Event": "Fed / FOMC", "When": "Calendar API pending", "Impact": "Rates can shift equity valuation multiples"},
            {"Event": "CPI / PPI", "When": "Calendar API pending", "Impact": "Inflation affects rates, tech, gold and bonds"},
            {"Event": "Payrolls / Jobs", "When": "Calendar API pending", "Impact": "Labor strength affects Fed expectations"},
            {"Event": "Selected ticker earnings", "When": "Earnings API pending", "Impact": "Earnings/guidance can dominate technicals"},
        ]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    elif page == "Alerts":
        st.markdown("### Alerts")
        configured = telegram_is_configured(telegram_token, telegram_chat_id)
        st.info("Telegram credentials are loaded only from environment/.env and are not displayed in the UI.")
        st.metric("Telegram Status", "Configured" if configured else "Not configured")

        alert_universe = tickers + [ticker for ticker in crypto_tickers if ticker not in tickers]
        default_alert_index = alert_universe.index(selected_ticker) if selected_ticker in alert_universe else 0
        alert_target = st.selectbox("Alert target asset", alert_universe, index=default_alert_index)
        tailor_to_target = st.checkbox(
            "Tailor scanner/report alerts to the selected target asset",
            value=True,
            help="When enabled, stock/crypto scanner alerts become a focused Telegram alert for the selected ticker instead of the whole watchlist.",
        )

        alert_type = st.selectbox(
            "Telegram message type",
            [
                "Full market briefing: stocks + crypto + news",
                "Stock scanner update",
                "Crypto scanner update",
                "Stock/business news only",
                "Crypto news only",
                "Both stock and crypto news",
                "Selected asset analyst report",
                "Selected crypto analyst report",
            ],
        )

        def build_target_asset_alert(target_ticker: str) -> str:
            target_is_crypto = is_crypto_ticker(target_ticker)
            target_period = crypto_period if target_is_crypto else period
            target_interval = crypto_interval if target_is_crypto else interval
            target_data = fetch_stock_data(target_ticker, target_period, target_interval)
            if target_data.empty:
                return f"No market data returned for {target_ticker}."
            target_enriched = add_indicators(target_data, fast_ema, slow_ema, rsi_window, sma_short, sma_long, bollinger_window)
            target_summary = summarize_signal(target_ticker, target_enriched)
            target_news = crypto_news if target_is_crypto else fetch_yahoo_ticker_news(target_ticker)
            target_ranked_news = enrich_news_items(target_news)
            target_report = generate_analyst_report(target_summary, target_ranked_news, combined_market_news)
            asset_label = "Crypto" if target_is_crypto else "Stock"
            return f"{asset_label} alert for {target_ticker}\n\n" + format_single_signal_message(target_summary, target_report)

        def build_alert_message() -> str:
            target_is_crypto = is_crypto_ticker(alert_target)
            if alert_type == "Stock scanner update":
                if tailor_to_target and not target_is_crypto:
                    return build_target_asset_alert(alert_target)
                return format_scan_message(scan, "Daily stock analyst update")
            if alert_type == "Crypto scanner update":
                if tailor_to_target and target_is_crypto:
                    return build_target_asset_alert(alert_target)
                return format_scan_message(crypto_scan, "Daily crypto analyst update") + "\n\n" + crypto_daily_report(crypto_scan, crypto_news)
            if alert_type == "Stock/business news only":
                if tailor_to_target and not target_is_crypto:
                    return format_news_message(f"Top news for {alert_target}", enrich_news_items(fetch_yahoo_ticker_news(alert_target)) + combined_market_news, limit=10)
                return format_news_message("Top stock/business news", ticker_news_ranked + combined_market_news, limit=10)
            if alert_type == "Crypto news only":
                return format_news_message(f"Top crypto news for {alert_target}" if target_is_crypto else "Top crypto news", crypto_news, limit=10)
            if alert_type == "Both stock and crypto news":
                return format_news_message("Top stock/business news", ticker_news_ranked + combined_market_news, limit=6) + "\n\n" + format_news_message("Top crypto news", crypto_news, limit=6)
            if alert_type == "Selected asset analyst report":
                return build_target_asset_alert(alert_target)
            if alert_type == "Selected crypto analyst report":
                if target_is_crypto:
                    return build_target_asset_alert(alert_target)
                if crypto_summary:
                    return format_single_signal_message(crypto_summary, crypto_report or crypto_daily_report(crypto_scan, crypto_news))
                return crypto_daily_report(crypto_scan, crypto_news)
            return format_combined_market_message(scan, crypto_scan, ticker_news_ranked + combined_market_news, crypto_news)

        preview = build_alert_message()
        st.text_area("Message preview", preview, height=260)
        send_col, test_col = st.columns([1, 1])
        with send_col:
            if st.button("Send selected Telegram alert", use_container_width=True):
                sent, detail = send_telegram_message(preview, telegram_token, telegram_chat_id)
                st.success(detail) if sent else st.warning(detail)
        with test_col:
            if st.button("Send Telegram test", use_container_width=True):
                sent, detail = send_telegram_message("Telegram test from Stock & Crypto Signal Analyst Dashboard.", telegram_token, telegram_chat_id)
                st.success(detail) if sent else st.warning(detail)

    elif page == "Reports":
        st.markdown("### Reports")
        card_html(f"<b>{escape(selected_ticker)} Analyst Report</b><br><br><span class='tiny'>{escape(analyst_report)}</span>")
        st.markdown("### Explainable AI Reasons")
        st.write(pipeline['forecast']['reasoning'])
        st.write(f"Decision: **{pipeline['forecast']['decision']}** | Confidence: **{pipeline['forecast']['confidence']}%** | 5-day forecast: **{pipeline['forecast']['next_5_day_direction']}**")
        render_indicator_snapshot(summary)
        report_text = format_single_signal_message(summary, analyst_report)
        st.download_button("Download selected stock report", report_text, file_name=f"{selected_ticker}_analyst_report.txt", use_container_width=True)

    elif page == "AI Chat":
        st.markdown("### AI Market Chat")
        st.caption("A social-style chat interface using the current stock/crypto analyst pipeline context.")
        if "chat_messages" not in st.session_state:
            st.session_state.chat_messages = [
                {"role": "assistant", "content": "Hi Joseph — ask me why an asset is bullish, which stock or crypto is risky, or what the current watchlist says."}
            ]

        chat_html = ["<div class='chat-shell'>"]
        for msg in st.session_state.chat_messages[-12:]:
            role = msg.get("role", "assistant")
            avatar = "J" if role == "user" else "AI"
            bubble = escape(str(msg.get("content", "")))
            chat_html.append(f"<div class='chat-msg {role}'><div class='chat-avatar'>{avatar}</div><div class='chat-bubble'>{bubble}</div></div>")
        chat_html.append("</div>")
        st.markdown("".join(chat_html), unsafe_allow_html=True)

        with st.form("ai_chat_form", clear_on_submit=True):
            q_col, b_col = st.columns([5, 1])
            with q_col:
                question = st.text_input("Message", label_visibility="collapsed", placeholder="Ask: Why is BTC risky? Which stock is safest? Compare Apple and Microsoft...")
            with b_col:
                submitted = st.form_submit_button("Send", use_container_width=True)
        if submitted and question.strip():
            combined_for_chat = pd.concat([scan, crypto_scan], ignore_index=True) if not crypto_scan.empty else scan
            answer = answer_ai_chat(question, summary, pipeline, scan, crypto_scan, crypto_news)
            st.session_state.chat_messages.append({"role": "user", "content": question.strip()})
            st.session_state.chat_messages.append({"role": "assistant", "content": answer})
            st.rerun()

        c1, c2, c3 = st.columns(3)
        if c1.button("Why this signal?", use_container_width=True):
            st.session_state.chat_messages.append({"role": "user", "content": "Why this signal?"})
            st.session_state.chat_messages.append({"role": "assistant", "content": answer_ai_chat("why this signal", summary, pipeline, scan, crypto_scan, crypto_news)})
            st.rerun()
        if c2.button("Safest assets", use_container_width=True):
            combined_for_chat = pd.concat([scan, crypto_scan], ignore_index=True) if not crypto_scan.empty else scan
            st.session_state.chat_messages.append({"role": "user", "content": "Which assets are safest?"})
            st.session_state.chat_messages.append({"role": "assistant", "content": answer_ai_chat("which stock is safest", summary, pipeline, scan, crypto_scan, crypto_news)})
            st.rerun()
        if c3.button("Crypto risk", use_container_width=True):
            st.session_state.chat_messages.append({"role": "user", "content": "What is the crypto risk today?"})
            st.session_state.chat_messages.append({"role": "assistant", "content": crypto_daily_report(crypto_scan, crypto_news)})
            st.rerun()

    elif page == "Settings":
        st.markdown("### Settings")
        st.info("API keys and Telegram credentials are intentionally not editable on the website. Put them in `.env` or environment variables to avoid leaking secrets.")
        settings = pd.DataFrame(
            [
                {"Setting": "Alpha Vantage", "Status": "Configured" if bool(alpha_vantage_key) else "Not configured", "Where to set": "ALPHA_VANTAGE_API_KEY in .env"},
                {"Setting": "LLM", "Status": "Configured" if bool(os.getenv("LLM_API_KEY") or os.getenv("OPENAI_API_KEY")) else "Fallback mode", "Where to set": "OPENAI_API_KEY or LLM_API_KEY in .env"},
                {"Setting": "Telegram", "Status": "Configured" if telegram_is_configured(telegram_token, telegram_chat_id) else "Not configured", "Where to set": "TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env"},
            ]
        )
        st.dataframe(settings, use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
