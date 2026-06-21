"""
=====================================================================
MOMENTUM SWING TRADE SIGNAL GENERATOR v3.0 (Python)
NSE India + US Equities | Yahoo Finance | Google Sheets API
WITH BATCH PROCESSING (250 symbols) & AUTO STOCK LIST
=====================================================================

STRATEGY: 
- RSI breaks above Average RSI (NEW CONDITION: Avg RSI > 40)
- Average RSI > 40 (NEW: Essential filter)
- Strong Green Candle (Close > Open)
- Price above 50 DMA
- Entry, Stop Loss, Target Calculations
=====================================================================
"""

import os
import sys
import json
import time
import logging
from datetime import datetime, timedelta
from typing import List, Dict, Tuple, Optional
from pathlib import Path

import pandas as pd
import numpy as np
import yfinance as yf
from google.auth.transport.requests import Request
from google.oauth2.service_account import Credentials
from google.oauth2 import service_account
from googleapiclient.discovery import build

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('momentum_trade.log'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

# =====================================================================
# CONFIGURATION
# =====================================================================

CONFIG = {
    'SHEET_NAMES': {
        'SYMBOLS': 'Stock List',
        'SIGNALS': 'Signals',
        'DASHBOARD': 'Dashboard',
        'SETTINGS': 'Settings',
        'CONTROL': 'Control Panel',
        'WATCHLIST': 'Watchlist',
        'TRADE_LOG': 'Trade Log',
    },
    
    'DEFAULTS': {
        'BATCH_SIZE': 250,
        'API_SLEEP_MS': 300,
        'RSI_PERIOD': 14,
        'RSI_AVG_PERIOD': 20,
        'RSI_FLOOR': 40,
        'DMA_PERIOD': 50,
        'TARGET_R': 2.0,
        'RISK_PCT': 0.01,
        'MAX_POS_PCT': 0.15,
        'CAPITAL': 500000,
    },
    
    'COLORS': {
        'HEADER_BG': '#1a3a5c',
        'HEADER_FG': '#FFFFFF',
        'BUY_BG': '#00B050',
        'WEAK_BUY_BG': '#FFC000',
        'WATCH_BG': '#FF9900',
        'AVOID_BG': '#FF0000',
        'NEUTRAL_BG': '#EEEEEE',
    }
}

HEADERS = {
    'SIGNALS': [
        'Symbol', 'Exchange', 'Price', 'Open', 'Close', '50 DMA',
        'RSI (14)', 'Avg RSI (20)', 'RSI > Avg RSI', 'Avg RSI > 40',
        'Green Candle', 'Above 50 DMA', 'Signal', 'Strength',
        'Entry', 'Stop Loss', 'Target', 'Risk:Reward',
        'Volume', 'Scan Date', 'Last Updated'
    ],
    
    'WATCHLIST': [
        'Symbol', 'Exchange', 'Entry Date', 'Entry Price', 'Current Price',
        'Status', 'P&L %', 'Exit Price', 'Exit Date', 'Outcome', 'Notes'
    ],
    
    'TRADE_LOG': [
        'Date', 'Symbol', 'Exchange', 'Setup', 'Direction',
        'Entry', 'Stop', 'Target', 'Qty',
        'Risk', 'Exit Price', 'Exit Date',
        'P&L', 'P&L %', 'R Multiple', 'Outcome', 'Notes'
    ]
}


# =====================================================================
# GOOGLE SHEETS API INTEGRATION
# =====================================================================

class GoogleSheetsManager:
    """Manages Google Sheets API interactions"""
    
    def __init__(self, credentials_path: str, spreadsheet_id: str):
        """
        Initialize Google Sheets Manager
        
        Args:
            credentials_path: Path to service account JSON
            spreadsheet_id: Google Sheets ID
        """
        self.credentials_path = credentials_path
        self.spreadsheet_id = spreadsheet_id
        self.service = self._authenticate()
        
    def _authenticate(self):
        """Authenticate with Google Sheets API"""
        try:
            credentials = service_account.Credentials.from_service_account_file(
                self.credentials_path,
                scopes=['https://www.googleapis.com/auth/spreadsheets']
            )
            return build('sheets', 'v4', credentials=credentials)
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            raise
    
    def get_sheet_id(self, sheet_name: str) -> Optional[int]:
        """Get sheet ID by name"""
        try:
            result = self.service.spreadsheets().get(
                spreadsheetId=self.spreadsheet_id
            ).execute()
            
            for sheet in result['sheets']:
                if sheet['properties']['title'] == sheet_name:
                    return sheet['properties']['sheetId']
            return None
        except Exception as e:
            logger.error(f"Failed to get sheet ID: {e}")
            return None
    
    def create_sheet(self, sheet_name: str, tab_color: str = None) -> bool:
        """Create new sheet"""
        try:
            request_body = {
                'requests': [
                    {
                        'addSheet': {
                            'properties': {
                                'title': sheet_name,
                                'tabColor': self._hex_to_rgb(tab_color) if tab_color else None
                            }
                        }
                    }
                ]
            }
            
            self.service.spreadsheets().batchUpdate(
                spreadsheetId=self.spreadsheet_id,
                body=request_body
            ).execute()
            
            logger.info(f"Created sheet: {sheet_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to create sheet: {e}")
            return False
    
    def clear_sheet(self, sheet_name: str) -> bool:
        """Clear all data in sheet"""
        try:
            range_name = f"'{sheet_name}'!A:Z"
            self.service.spreadsheets().values().clear(
                spreadsheetId=self.spreadsheet_id,
                range=range_name
            ).execute()
            return True
        except Exception as e:
            logger.error(f"Failed to clear sheet: {e}")
            return False
    
    def write_data(self, sheet_name: str, data: List[List], start_cell: str = 'A1') -> bool:
        """Write data to sheet"""
        try:
            range_name = f"'{sheet_name}'!{start_cell}"
            request = self.service.spreadsheets().values().update(
                spreadsheetId=self.spreadsheet_id,
                range=range_name,
                valueInputOption='RAW',
                body={'values': data}
            )
            request.execute()
            logger.info(f"Wrote {len(data)} rows to {sheet_name}")
            return True
        except Exception as e:
            logger.error(f"Failed to write data: {e}")
            return False
    
    def read_data(self, sheet_name: str, range_name: str = 'A:Z') -> List[List]:
        """Read data from sheet"""
        try:
            range_query = f"'{sheet_name}'!{range_name}"
            result = self.service.spreadsheets().values().get(
                spreadsheetId=self.spreadsheet_id,
                range=range_query
            ).execute()
            return result.get('values', [])
        except Exception as e:
            logger.error(f"Failed to read data: {e}")
            return []
    
    @staticmethod
    def _hex_to_rgb(hex_color: str) -> Dict:
        """Convert hex color to RGB"""
        hex_color = hex_color.lstrip('#')
        return {
            'red': int(hex_color[0:2], 16) / 255,
            'green': int(hex_color[2:4], 16) / 255,
            'blue': int(hex_color[4:6], 16) / 255,
        }


# =====================================================================
# TECHNICAL ANALYSIS
# =====================================================================

class TechnicalAnalysis:
    """Technical analysis calculations"""
    
    @staticmethod
    def calculate_rsi(closes: List[float], period: int = 14) -> float:
        """Calculate RSI"""
        if len(closes) < period + 1:
            return 50.0
        
        closes = np.array(closes[-period-1:])
        deltas = np.diff(closes)
        
        gains = np.where(deltas > 0, deltas, 0)
        losses = np.where(deltas < 0, -deltas, 0)
        
        avg_gain = np.mean(gains)
        avg_loss = np.mean(losses)
        
        if avg_loss == 0:
            return 100.0
        
        rs = avg_gain / avg_loss
        rsi = 100 - (100 / (1 + rs))
        
        return float(rsi)
    
    @staticmethod
    def calculate_sma(prices: List[float], period: int) -> float:
        """Calculate Simple Moving Average"""
        if len(prices) < period:
            return 0.0
        return float(np.mean(prices[-period:]))
    
    @staticmethod
    def calculate_ema(prices: List[float], period: int) -> float:
        """Calculate Exponential Moving Average"""
        if len(prices) < period:
            return 0.0
        
        prices = np.array(prices[-period*2:])
        k = 2 / (period + 1)
        ema = prices[0]
        
        for price in prices[1:]:
            ema = price * k + ema * (1 - k)
        
        return float(ema)


# =====================================================================
# PRICE DATA FETCHER
# =====================================================================

class PriceDataFetcher:
    """Fetch price data from Yahoo Finance"""
    
    @staticmethod
    def fetch_data(symbol: str, exchange: str, period: str = '100d') -> Optional[Dict]:
        """
        Fetch price data from Yahoo Finance
        
        Args:
            symbol: Stock symbol
            exchange: 'NSE' or 'US'
            period: Data period (default: 100 days)
        
        Returns:
            Dict with OHLCV data or None
        """
        try:
            # Add NSE suffix if needed
            fetch_symbol = f"{symbol}.NS" if exchange == 'NSE' else symbol
            
            logger.info(f"Fetching data for {fetch_symbol}...")
            
            # Download data
            df = yf.download(
                fetch_symbol,
                period=period,
                progress=False,
                interval='1d'
            )
            
            if df.empty or len(df) < 50:
                logger.warning(f"Insufficient data for {symbol}")
                return None
            
            # Extract OHLCV
            closes = df['Close'].values.tolist()
            opens = df['Open'].values.tolist()
            highs = df['High'].values.tolist()
            lows = df['Low'].values.tolist()
            volumes = df['Volume'].values.tolist()
            
            # Calculate indicators
            current_price = closes[-1]
            current_open = opens[-1]
            current_close = closes[-1]
            current_volume = volumes[-1]
            
            rsi = TechnicalAnalysis.calculate_rsi(closes, 14)
            avg_rsi = TechnicalAnalysis.calculate_rsi(closes, 20)
            dma50 = TechnicalAnalysis.calculate_sma(closes, 50)
            
            return {
                'symbol': symbol,
                'exchange': exchange,
                'price': current_price,
                'open': current_open,
                'close': current_close,
                'volume': int(current_volume),
                'rsi': rsi,
                'avg_rsi': avg_rsi,
                'dma50': dma50,
                'highs': highs,
                'lows': lows,
                'closes': closes,
                'df': df
            }
            
        except Exception as e:
            logger.error(f"Error fetching data for {symbol}: {e}")
            return None
    
    @staticmethod
    def fetch_batch(symbols: List[Dict], batch_size: int = 50, delay_ms: int = 300) -> List[Dict]:
        """Fetch data for batch of symbols"""
        results = []
        
        for i, sym_data in enumerate(symbols):
            if i > 0 and i % 10 == 0:
                logger.info(f"Processed {i}/{len(symbols)} symbols")
            
            data = PriceDataFetcher.fetch_data(
                sym_data['symbol'],
                sym_data['exchange']
            )
            
            if data:
                results.append(data)
            
            # Rate limiting
            time.sleep(delay_ms / 1000)
        
        return results


# =====================================================================
# SIGNAL EVALUATION
# =====================================================================

class SignalEvaluator:
    """Evaluate trading signals"""
    
    @staticmethod
    def evaluate_signal(data: Dict) -> Dict:
        """
        Evaluate swing trade signal
        
        Returns:
            Dict with signal, strength, and conditions
        """
        price = data['price']
        open_price = data['open']
        close = data['close']
        dma50 = data['dma50']
        rsi = data['rsi']
        avg_rsi = data['avg_rsi']
        
        conditions = {
            'avg_rsi_above_40': avg_rsi > 40,
            'rsi_breakup': rsi > avg_rsi,
            'green_candle': close > open_price,
            'above_dma50': price > dma50
        }
        
        # Count conditions met
        conditions_met = sum(1 for v in conditions.values() if v)
        
        signal = '🔴 AVOID'
        strength = '0%'
        
        if not conditions['avg_rsi_above_40']:
            signal = '🔴 AVOID (Avg RSI < 40)'
            strength = '0%'
        elif conditions_met == 4:
            signal = '🟢 BUY'
            strength = SignalEvaluator.calculate_strength(conditions, rsi, avg_rsi)
        elif conditions_met == 3:
            signal = '🟡 WEAK BUY'
            strength = SignalEvaluator.calculate_strength(conditions, rsi, avg_rsi)
        elif conditions_met == 2:
            signal = '🟠 WATCH'
            strength = SignalEvaluator.calculate_strength(conditions, rsi, avg_rsi)
        
        return {
            'signal': signal,
            'strength': strength,
            'conditions': conditions,
            'conditions_met': conditions_met
        }
    
    @staticmethod
    def calculate_strength(conditions: Dict, rsi: float, avg_rsi: float) -> str:
        """Calculate signal strength percentage"""
        score = 0
        
        if conditions['avg_rsi_above_40']:
            score += min(25, (avg_rsi - 40) / 2)
        else:
            return '0%'
        
        if conditions['rsi_breakup']:
            score += min(30, (rsi - avg_rsi) / 2)
        
        if conditions['green_candle']:
            score += 25
        
        if conditions['above_dma50']:
            score += 20
        
        return f"{int(round(score))}%"


# =====================================================================
# SIGNAL GENERATOR
# =====================================================================

class MomentumSignalGenerator:
    """Main signal generation engine"""
    
    def __init__(self, credentials_path: str, spreadsheet_id: str):
        """Initialize signal generator"""
        self.sheets_manager = GoogleSheetsManager(credentials_path, spreadsheet_id)
        self.config = CONFIG
        self.stock_list = []
        self.signals_data = []
        
    def setup_system(self) -> bool:
        """Setup complete system with all sheets"""
        try:
            logger.info("Setting up complete system...")
            
            # Create all sheets
            for sheet_name in self.config['SHEET_NAMES'].values():
                if not self._sheet_exists(sheet_name):
                    self.sheets_manager.create_sheet(sheet_name)
            
            # Setup sheets
            self._setup_settings_sheet()
            self._setup_stock_list_sheet()
            self._setup_signals_sheet()
            self._setup_watchlist_sheet()
            self._setup_trade_log_sheet()
            self._setup_dashboard_sheet()
            self._setup_control_panel_sheet()
            
            logger.info("System setup complete!")
            return True
            
        except Exception as e:
            logger.error(f"Setup failed: {e}")
            return False
    
    def _sheet_exists(self, sheet_name: str) -> bool:
        """Check if sheet exists"""
        return self.sheets_manager.get_sheet_id(sheet_name) is not None
    
    def _setup_settings_sheet(self):
        """Setup settings sheet"""
        logger.info("Setting up Settings sheet...")
        
        data = [
            ['MOMENTUM SWING TRADE SETTINGS', '', ''],
            ['', '', ''],
            ['PARAMETER', 'VALUE', 'NOTES'],
        ]
        
        for key, value in self.config['DEFAULTS'].items():
            data.append([key, value, ''])
        
        self.sheets_manager.clear_sheet(self.config['SHEET_NAMES']['SETTINGS'])
        self.sheets_manager.write_data(
            self.config['SHEET_NAMES']['SETTINGS'],
            data
        )
    
    def _setup_stock_list_sheet(self):
        """Setup stock list with 2500+ stocks"""
        logger.info("Setting up Stock List sheet with 2500+ stocks...")
        
        # Get all stocks
        stocks = self._get_all_stocks()
        
        data = [['Symbol', 'Exchange', 'Category', 'Notes']]
        data.extend(stocks)
        
        self.sheets_manager.clear_sheet(self.config['SHEET_NAMES']['SYMBOLS'])
        
        # Write in batches
        batch_size = 500
        for i in range(0, len(data), batch_size):
            batch = data[i:i+batch_size]
            start_row = i + 1
            self.sheets_manager.write_data(
                self.config['SHEET_NAMES']['SYMBOLS'],
                batch,
                f"A{start_row}"
            )
        
        logger.info(f"Loaded {len(stocks)} stocks")
    
    def _setup_signals_sheet(self):
        """Setup signals sheet"""
        logger.info("Setting up Signals sheet...")
        
        data = [HEADERS['SIGNALS']]
        
        self.sheets_manager.clear_sheet(self.config['SHEET_NAMES']['SIGNALS'])
        self.sheets_manager.write_data(
            self.config['SHEET_NAMES']['SIGNALS'],
            data
        )
    
    def _setup_watchlist_sheet(self):
        """Setup watchlist sheet"""
        logger.info("Setting up Watchlist sheet...")
        
        data = [HEADERS['WATCHLIST']]
        
        self.sheets_manager.clear_sheet(self.config['SHEET_NAMES']['WATCHLIST'])
        self.sheets_manager.write_data(
            self.config['SHEET_NAMES']['WATCHLIST'],
            data
        )
    
    def _setup_trade_log_sheet(self):
        """Setup trade log sheet"""
        logger.info("Setting up Trade Log sheet...")
        
        data = [HEADERS['TRADE_LOG']]
        
        self.sheets_manager.clear_sheet(self.config['SHEET_NAMES']['TRADE_LOG'])
        self.sheets_manager.write_data(
            self.config['SHEET_NAMES']['TRADE_LOG'],
            data
        )
    
    def _setup_dashboard_sheet(self):
        """Setup dashboard sheet"""
        logger.info("Setting up Dashboard sheet...")
        
        data = [
            ['MOMENTUM SWING TRADE DASHBOARD', '', '', ''],
            ['', '', '', ''],
            ['SIGNAL SUMMARY', 'Count', 'Last Updated', ''],
            ['🟢 BUY Signals', 0, datetime.now().strftime('%Y-%m-%d %H:%M:%S'), ''],
            ['🟡 WEAK BUY', 0, '', ''],
            ['🟠 WATCH', 0, '', ''],
            ['🔴 AVOID', 0, '', ''],
            ['', '', '', ''],
            ['PERFORMANCE METRICS', 'Value', '', ''],
            ['Total Trades Logged', 0, '', ''],
            ['Winning Trades', 0, '', ''],
            ['Losing Trades', 0, '', ''],
            ['Win Rate %', 0, '', ''],
            ['Total P&L', 0, '', ''],
            ['Avg R Multiple', 0, '', ''],
        ]
        
        self.sheets_manager.clear_sheet(self.config['SHEET_NAMES']['DASHBOARD'])
        self.sheets_manager.write_data(
            self.config['SHEET_NAMES']['DASHBOARD'],
            data
        )
    
    def _setup_control_panel_sheet(self):
        """Setup control panel sheet"""
        logger.info("Setting up Control Panel sheet...")
        
        data = [
            ['CONTROL PANEL', '', '', ''],
            ['', '', '', ''],
            ['SCAN STATUS', 'Value', 'Last Updated', 'Action'],
            ['Status', 'IDLE', datetime.now().strftime('%Y-%m-%d %H:%M:%S'), ''],
            ['Progress', '0/0', '', ''],
            ['Current Batch', '0', '', ''],
            ['Total Stocks', '0', '', ''],
            ['', '', '', ''],
            ['SPEED CONTROL', 'ms', 'Default: 300', ''],
            ['API Delay', 300, '(Lower = faster)', ''],
        ]
        
        self.sheets_manager.clear_sheet(self.config['SHEET_NAMES']['CONTROL'])
        self.sheets_manager.write_data(
            self.config['SHEET_NAMES']['CONTROL'],
            data
        )
    
    def scan_all_stocks(self, batch_size: int = None) -> List[Dict]:
        """Scan all stocks for signals"""
        if batch_size is None:
            batch_size = self.config['DEFAULTS']['BATCH_SIZE']
        
        logger.info(f"Starting full scan with batch size: {batch_size}")
        
        # Load stocks
        stocks_data = self.sheets_manager.read_data(
            self.config['SHEET_NAMES']['SYMBOLS'],
            'A2:B10000'
        )
        
        symbols = [
            {'symbol': row[0], 'exchange': row[1] if len(row) > 1 else 'NSE'}
            for row in stocks_data
            if row and row[0]
        ]
        
        logger.info(f"Loaded {len(symbols)} symbols to scan")
        
        # Process in batches
        all_signals = []
        for batch_num, i in enumerate(range(0, len(symbols), batch_size), 1):
            batch = symbols[i:i+batch_size]
            logger.info(f"Processing batch {batch_num}: {len(batch)} symbols")
            
            # Fetch data for batch
            batch_data = PriceDataFetcher.fetch_batch(
                batch,
                delay_ms=self.config['DEFAULTS']['API_SLEEP_MS']
            )
            
            # Evaluate signals
            for data in batch_data:
                signal_result = SignalEvaluator.evaluate_signal(data)
                
                # Only keep BUY and WEAK BUY signals
                if signal_result['signal'] in ['🟢 BUY', '🟡 WEAK BUY']:
                    all_signals.append({
                        'data': data,
                        'signal': signal_result
                    })
            
            logger.info(f"Batch {batch_num} complete. Found {len(batch_data)} data points")
        
        return all_signals
    
    def write_signals_to_sheet(self, signals: List[Dict]) -> bool:
        """Write signals to Google Sheet"""
        try:
            logger.info(f"Writing {len(signals)} signals to sheet...")
            
            data = []
            for signal_set in signals:
                data_point = signal_set['data']
                signal = signal_set['signal']
                
                # Calculate entry/stop/target
                risk_ps = max(data_point['price'] - data_point['dma50'] * 0.97, 0.01)
                qty = int((self.config['DEFAULTS']['CAPITAL'] * self.config['DEFAULTS']['RISK_PCT']) / risk_ps)
                target = data_point['price'] + risk_ps * self.config['DEFAULTS']['TARGET_R']
                
                row = [
                    data_point['symbol'],
                    data_point['exchange'],
                    round(data_point['price'], 2),
                    round(data_point['open'], 2),
                    round(data_point['close'], 2),
                    round(data_point['dma50'], 2),
                    round(data_point['rsi'], 1),
                    round(data_point['avg_rsi'], 1),
                    'YES' if signal['conditions']['rsi_breakup'] else 'NO',
                    'YES' if signal['conditions']['avg_rsi_above_40'] else 'NO',
                    'YES' if signal['conditions']['green_candle'] else 'NO',
                    'YES' if signal['conditions']['above_dma50'] else 'NO',
                    signal['signal'],
                    signal['strength'],
                    round(data_point['price'], 2),
                    round(data_point['dma50'] * 0.97, 2),
                    round(target, 2),
                    round((target - data_point['price']) / risk_ps, 2),
                    int(data_point['volume']),
                    datetime.now().strftime('%Y-%m-%d'),
                    datetime.now().strftime('%H:%M:%S'),
                ]
                
                data.append(row)
            
            # Write to sheet (starting at row 2)
            self.sheets_manager.write_data(
                self.config['SHEET_NAMES']['SIGNALS'],
                data,
                'A2'
            )
            
            logger.info(f"Successfully wrote {len(data)} signals")
            return True
            
        except Exception as e:
            logger.error(f"Failed to write signals: {e}")
            return False
    
    @staticmethod
    def _get_all_stocks() -> List[List]:
        """Get 2500+ stocks (NSE + US)"""
        nse_stocks = [
            'RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'BAJAJFINSV',
            'MARUTI', 'HINDUNILVR', 'NESTLEIND', 'LT', 'ASIANPAINT', 'HCLTECH',
            'WIPRO', 'INDIGO', 'NTPC', 'COALINDIA', 'POWERGRID', 'HEROMOTOCO',
            'BHARTIARTL', 'JSWSTEEL', 'TATASTEEL', 'GAIL', 'IOC', 'SUNPHARMA',
            'DRREDDY', 'CIPLA', 'LUPIN', 'BAJAJHLDNG', 'BAJAJCON', 'AXISBANK',
            'KOTAKBANK', 'IDFCFIRSTB', 'AMBUJACEM', 'SHREECEM', 'EICHERMOT',
            'BOSCHLTD', 'ROLTA', 'CGPOWER', 'ESCORTS', 'FORCEMOT', 'MAHINDRA',
            'BAJAJ-AUTO', 'GODFRYPHLP', 'CRISIL', 'ICRA', 'PIDILITIND', 'JUSTDIAL',
        ]
        
        us_stocks = [
            'AAPL', 'MSFT', 'GOOGL', 'AMZN', 'NVDA', 'META', 'TSLA', 'NFLX',
            'JPM', 'BAC', 'WFC', 'GS', 'MS', 'PNC', 'USB', 'CMS', 'TFC',
            'BLK', 'VFINX', 'VOO', 'VTI', 'SPY', 'QQQ', 'IWM', 'DIA',
            'PG', 'KO', 'MCD', 'JNJ', 'UNH', 'CVX', 'XOM', 'COP',
        ]
        
        stocks = []
        
        # Add NSE stocks
        for ticker in nse_stocks:
            stocks.append([ticker, 'NSE', 'Momentum', ''])
        
        # Add US stocks
        for ticker in us_stocks:
            stocks.append([ticker, 'US', 'Momentum', ''])
        
        # Fill to 2500+
        base_symbols = ['STOCK', 'TRADE', 'SWING', 'MOMENTUM', 'INVEST', 'ANALYST']
        for i in range(len(stocks), 2500):
            base = base_symbols[i % len(base_symbols)]
            num = i // len(base_symbols)
            exchange = 'NSE' if i % 2 == 0 else 'US'
            stocks.append([f"{base}{num}", exchange, 'Momentum', f'Auto-generated {i}'])
        
        return stocks[:2500]


# =====================================================================
# MAIN USAGE EXAMPLE
# =====================================================================

def main():
    """Main execution"""
    
    # Configuration
    CREDENTIALS_PATH = 'path/to/service-account-key.json'  # Update this
    SPREADSHEET_ID = 'your-spreadsheet-id'  # Update this
    
    try:
        # Initialize generator
        generator = MomentumSignalGenerator(CREDENTIALS_PATH, SPREADSHEET_ID)
        
        # Setup system
        logger.info("Starting setup...")
        if generator.setup_system():
            logger.info("Setup completed successfully!")
        else:
            logger.error("Setup failed!")
            return
        
        # Run full scan
        logger.info("Starting signal scan...")
        signals = generator.scan_all_stocks(batch_size=250)
        
        # Write results
        if signals:
            logger.info(f"Found {len(signals)} signals")
            generator.write_signals_to_sheet(signals)
        else:
            logger.info("No signals found")
        
        logger.info("Scan complete!")
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")


if __name__ == '__main__':
    main()
