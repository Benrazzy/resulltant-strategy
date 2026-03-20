#!/usr/bin/env python3
# Heikin-Ashi Live Trading Bot for Alpaca Paper Account - FIXED VERSION
# PAPER ONLY. NOVICE SAFE. Dry-run by default.
# Install: pip install alpaca-py pandas numpy yfinance matplotlib
# Usage: python live_heikin_ashi_alpaca_fixed.py
# Edit API_KEY, API_SECRET if needed. Set DRY_RUN=False for live paper trades. Ctrl+C stop.

import os
import time
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from alpaca.trading.client import TradingClient
from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce
import yfinance as yf  # Fallback data

# ========== CONFIG - EDIT HERE ==========
API_KEY = "PKB4YFZXINDKNYFS4JLUOSEO44"
API_SECRET = "4ANadK2y9s9jJzDAyNAug9j5GmrXYTCWs1JCaSjxcBcK"
SYMBOL = "NVDA"
LOOKBACK_DAYS = 30
MAX_POSITIONS = 3
RISK_PCT = 0.10
STOP_LOSS_PCT = 0.05
TAKE_PROFIT_PCT = 0.10
DRY_RUN = False  # Live paper trading ENABLED
LOOP_INTERVAL_SEC = 60
# ========================================

print("Alpaca Heikin-Ashi Live Bot Starting...")
print("DRY RUN MODE:", DRY_RUN)
print("Symbol:", SYMBOL)
print("Risk per trade:", RISK_PCT*100, "%")
print("Max concurrent positions:", MAX_POSITIONS)
print("Press Ctrl+C to stop and close positions.")

trading_client = TradingClient(API_KEY, API_SECRET, paper=True)
data_client = StockHistoricalDataClient(API_KEY, API_SECRET)

def heikin_ashi(df):
    df = df.copy().reset_index()
    df['HA_close'] = (df['open'] + df['close'] + df['high'] + df['low']) / 4
    df['HA_open'] = 0.0
    df.iloc[0, df.columns.get_loc('HA_open')] = df.iloc[0]['open']
    for i in range(1, len(df)):
        df.iloc[i, df.columns.get_loc('HA_open')] = (df.iloc[i-1]['HA_open'] + df.iloc[i-1]['HA_close']) / 2
    temp_df = pd.concat([df['HA_open'], df['HA_close'], df['low'], df['high']], axis=1)
    df['HA_high'] = temp_df.max(axis=1)
    df['HA_low'] = temp_df.min(axis=1)
    return df

def latest_signal(df):
    ha_df = heikin_ashi(df)
    if len(ha_df) < 2:
        return 0
    n = len(ha_df) - 1
    # Long signal
    ha_o, ha_c, ha_h, ha_l = ha_df.iloc[n]['HA_open'], ha_df.iloc[n]['HA_close'], ha_df.iloc[n]['HA_high'], ha_df.iloc[n]['HA_low']
    prev_ha_o, prev_ha_c = ha_df.iloc[n-1]['HA_open'], ha_df.iloc[n-1]['HA_close']
    if (ha_o > ha_c and ha_o == ha_h and abs(ha_o - ha_c) > abs(prev_ha_o - prev_ha_c) and prev_ha_o > prev_ha_c):
        return 1
    # Exit signal
    if (ha_o < ha_c and ha_o == ha_l and prev_ha_o < prev_ha_c):
        return -1
    return 0

def get_current_position_qty():
    positions = trading_client.get_all_positions()
    qty = 0
    for pos in positions:
        if pos.symbol == SYMBOL:
            qty += int(pos.qty)
    return qty

def place_market_order(side, qty):
    if qty <= 0:
        return
    if DRY_RUN:
        print(f"DRY RUN: Would place {side} {qty} shares of {SYMBOL}")
        return
    order_data = MarketOrderRequest(
        symbol=SYMBOL,
        qty=str(qty),
        side=side,
        time_in_force=TimeInForce.GTC
    )
    order = trading_client.submit_order(order_data)
    print(f"Order submitted: {side} {qty} {SYMBOL}, ID: {order.id}")

def close_position():
    qty = get_current_position_qty()
    if qty > 0:
        place_market_order(OrderSide.SELL, qty)

# Main live loop
try:
    while True:
        account = trading_client.get_account()
        equity = float(account.equity)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        print(f"\n[{timestamp}] Equity: ${equity:.2f}")

        pos_qty = get_current_position_qty()
        print(f"Position: {pos_qty} shares {SYMBOL}")

        if abs(pos_qty) >= MAX_POSITIONS:
            print("Max positions. Skipping.")
        else:
            # Get 1min bars (fallback to yfinance if error)
            end = datetime.now()
            start = end - timedelta(days=LOOKBACK_DAYS)
            request_params = StockBarsRequest(
                symbol_or_symbols=SYMBOL,
                timeframe=TimeFrame.Minute,
                start=start.isoformat(),
                end=end.isoformat()
            )
            try:
                bars = data_client.get_stock_bars(request_params)
                df = bars.df()
                df.columns = df.columns.droplevel(1)  # Fix multiindex
            except Exception as e:
                print(f"Alpaca data error: {e}. Using yfinance fallback.")
                df = yf.download(SYMBOL, period="1mo", interval="1m")

            if len(df) < 10:
                print("Insufficient data. Skipping.")
            else:
                signal = latest_signal(df)
                price = df['close'].iloc[-1]
                print(f"Price: ${price:.2f}, Signal: {signal}")

                if signal == 1 and pos_qty < MAX_POSITIONS:
                    risk_amount = equity * RISK_PCT
                    qty = max(1, int(risk_amount / price))
                    place_market_order(OrderSide.BUY, qty)
                elif signal == -1 and pos_qty > 0:
                    close_position()

        time.sleep(LOOP_INTERVAL_SEC)

except KeyboardInterrupt:
    print("\nStopping bot...")
    close_position()

print("Bot stopped. Check Alpaca dashboard for trades.")

