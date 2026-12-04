import streamlit as st
import pandas as pd
import requests
from bs4 import BeautifulSoup
import json
import plotly.graph_objects as go
from datetime import datetime, timedelta
import time

# Page configuration
st.set_page_config(
    page_title="Live Stock Tracker",
    page_icon="📈",
    layout="wide"
)

# Custom CSS
st.markdown("""
    <style>
    .big-font {
        font-size:50px !important;
        font-weight: bold;
    }
    .metric-card {
        background-color: #f0f2f6;
        padding: 20px;
        border-radius: 10px;
        margin: 10px 0;
    }
    </style>
    """, unsafe_allow_html=True)

# Function to fetch NSE India stock data
def fetch_nse_stock(symbol):
    """Fetch stock data from NSE India"""
    try:
        # Remove .NS suffix if present
        symbol = symbol.replace('.NS', '').upper()
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json',
            'Accept-Language': 'en-US,en;q=0.9',
        }
        
        session = requests.Session()
        
        # Get cookies first
        session.get('https://www.nseindia.com', headers=headers, timeout=10)
        
        # Fetch stock quote
        url = f'https://www.nseindia.com/api/quote-equity?symbol={symbol}'
        response = session.get(url, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            price_info = data.get('priceInfo', {})
            
            return {
                'symbol': symbol,
                'name': data.get('info', {}).get('companyName', symbol),
                'price': price_info.get('lastPrice', 0),
                'change': price_info.get('change', 0),
                'pChange': price_info.get('pChange', 0),
                'open': price_info.get('open', 0),
                'high': price_info.get('intraDayHighLow', {}).get('max', 0),
                'low': price_info.get('intraDayHighLow', {}).get('min', 0),
                'previousClose': price_info.get('previousClose', 0),
                'volume': data.get('preOpenMarket', {}).get('totalTradedVolume', 0),
                'week52High': price_info.get('weekHighLow', {}).get('max', 0),
                'week52Low': price_info.get('weekHighLow', {}).get('min', 0),
                'success': True
            }
        else:
            return {'success': False, 'error': 'Failed to fetch data from NSE'}
            
    except Exception as e:
        return {'success': False, 'error': str(e)}

# Function to fetch data from Yahoo Finance website (scraping)
def fetch_yahoo_finance(symbol):
    """Scrape stock data from Yahoo Finance website"""
    try:
        # Add .NS for Indian stocks if not present
        if symbol.upper() in ['RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'WIPRO', 'ITC']:
            symbol = symbol + '.NS'
        
        url = f'https://finance.yahoo.com/quote/{symbol}'
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        response = requests.get(url, headers=headers, timeout=10)
        soup = BeautifulSoup(response.content, 'html.parser')
        
        # Try to find price data
        price_elem = soup.find('fin-streamer', {'data-symbol': symbol, 'data-field': 'regularMarketPrice'})
        change_elem = soup.find('fin-streamer', {'data-symbol': symbol, 'data-field': 'regularMarketChange'})
        change_percent_elem = soup.find('fin-streamer', {'data-symbol': symbol, 'data-field': 'regularMarketChangePercent'})
        
        if price_elem:
            price = float(price_elem.get('value', 0))
            change = float(change_elem.get('value', 0)) if change_elem else 0
            change_percent = float(change_percent_elem.get('value', 0)) if change_percent_elem else 0
            
            # Get additional data from the summary table
            data_dict = {}
            tables = soup.find_all('table')
            for table in tables:
                rows = table.find_all('tr')
                for row in rows:
                    cols = row.find_all('td')
                    if len(cols) == 2:
                        key = cols[0].get_text().strip()
                        value = cols[1].get_text().strip()
                        data_dict[key] = value
            
            return {
                'symbol': symbol,
                'name': symbol,
                'price': price,
                'change': change,
                'pChange': change_percent,
                'open': data_dict.get('Open', 'N/A'),
                'high': data_dict.get("Day's Range", 'N/A').split(' - ')[1] if "Day's Range" in data_dict else 'N/A',
                'low': data_dict.get("Day's Range", 'N/A').split(' - ')[0] if "Day's Range" in data_dict else 'N/A',
                'previousClose': data_dict.get('Previous Close', 'N/A'),
                'volume': data_dict.get('Volume', 'N/A'),
                'week52High': data_dict.get('52 Week Range', 'N/A').split(' - ')[1] if '52 Week Range' in data_dict else 'N/A',
                'week52Low': data_dict.get('52 Week Range', 'N/A').split(' - ')[0] if '52 Week Range' in data_dict else 'N/A',
                'marketCap': data_dict.get('Market Cap', 'N/A'),
                'success': True
            }
        else:
            return {'success': False, 'error': 'Could not parse data from Yahoo Finance'}
            
    except Exception as e:
        return {'success': False, 'error': str(e)}

# Function to fetch NIFTY50 index
def fetch_nifty50():
    """Fetch NIFTY50 index data"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'application/json',
        }
        
        session = requests.Session()
        session.get('https://www.nseindia.com', headers=headers, timeout=10)
        
        url = 'https://www.nseindia.com/api/allIndices'
        response = session.get(url, headers=headers, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            for index in data.get('data', []):
                if index.get('index') == 'NIFTY 50':
                    return {
                        'symbol': 'NIFTY 50',
                        'name': 'NIFTY 50',
                        'price': index.get('last', 0),
                        'change': index.get('change', 0),
                        'pChange': index.get('percentChange', 0),
                        'open': index.get('open', 0),
                        'high': index.get('high', 0),
                        'low': index.get('low', 0),
                        'previousClose': index.get('previousClose', 0),
                        'success': True
                    }
        
        return {'success': False, 'error': 'Failed to fetch NIFTY50 data'}
        
    except Exception as e:
        return {'success': False, 'error': str(e)}

# Title
st.title("📈 Live Stock Price Tracker (No API)")
st.markdown("*Fetching data via web scraping - No API keys required*")
st.markdown("---")

# Sidebar
with st.sidebar:
    st.header("🔍 Search Stock")
    
    # Data source selection
    data_source = st.radio(
        "Select Data Source",
        ["NSE India", "Yahoo Finance", "NIFTY 50 Index"],
        help="Choose where to fetch stock data from"
    )
    
    # Stock symbol input
    if data_source != "NIFTY 50 Index":
        stock_symbol = st.text_input(
            "Enter Stock Symbol",
            placeholder="e.g., RELIANCE, TCS, INFY",
            help="Enter stock symbol without .NS suffix for NSE"
        )
    else:
        stock_symbol = "NIFTY50"
    
    # Popular Indian stocks
    if data_source == "NSE India":
        st.subheader("Popular NSE Stocks")
        popular_stocks = {
            "Reliance": "RELIANCE",
            "TCS": "TCS",
            "HDFC Bank": "HDFCBANK",
            "Infosys": "INFY",
            "ICICI Bank": "ICICIBANK",
            "Wipro": "WIPRO",
            "ITC": "ITC",
            "SBI": "SBIN",
            "Bharti Airtel": "BHARTIARTL",
            "Maruti": "MARUTI"
        }
        
        selected_stock = st.selectbox("Quick Select:", [""] + list(popular_stocks.keys()))
        
        if selected_stock and st.button("Load Stock", type="primary"):
            stock_symbol = popular_stocks[selected_stock]
    
    st.markdown("---")
    
    # Auto-refresh toggle
    st.subheader("🔄 Auto Refresh")
    auto_refresh = st.checkbox("Enable Auto Refresh (30s)", value=False)
    refresh_interval = st.slider("Refresh Interval (seconds)", 10, 120, 30)
    
    if auto_refresh:
        st.info(f"Data refreshes every {refresh_interval} seconds")
    
    # Manual refresh button
    if st.button("🔄 Refresh Now"):
        st.rerun()

# Main content
if stock_symbol:
    try:
        with st.spinner(f"Fetching live data for {stock_symbol}..."):
            # Fetch data based on selected source
            if data_source == "NIFTY 50 Index":
                stock_data = fetch_nifty50()
            elif data_source == "NSE India":
                stock_data = fetch_nse_stock(stock_symbol)
            else:  # Yahoo Finance
                stock_data = fetch_yahoo_finance(stock_symbol)
            
            if not stock_data.get('success'):
                st.error(f"❌ Error: {stock_data.get('error', 'Unknown error')}")
                st.info("💡 Tips:")
                st.write("- For NSE stocks, use symbols like RELIANCE, TCS, INFY (without .NS)")
                st.write("- Try switching between NSE India and Yahoo Finance sources")
                st.write("- Check if the stock symbol is correct")
                st.stop()
            
            # Display main metrics
            col1, col2, col3, col4 = st.columns(4)
            
            currency = "₹" if data_source in ["NSE India", "NIFTY 50 Index"] else "$"
            
            with col1:
                st.metric(
                    label=stock_data.get('name', stock_symbol),
                    value=f"{currency}{stock_data['price']:.2f}",
                    delta=f"{stock_data['change']:.2f} ({stock_data['pChange']:.2f}%)"
                )
            
            with col2:
                high_val = stock_data.get('high', 0)
                if isinstance(high_val, str):
                    high_val = float(high_val.replace(',', '')) if high_val != 'N/A' else 0
                st.metric(
                    label="Day High",
                    value=f"{currency}{high_val:.2f}" if high_val else "N/A"
                )
            
            with col3:
                low_val = stock_data.get('low', 0)
                if isinstance(low_val, str):
                    low_val = float(low_val.replace(',', '')) if low_val != 'N/A' else 0
                st.metric(
                    label="Day Low",
                    value=f"{currency}{low_val:.2f}" if low_val else "N/A"
                )
            
            with col4:
                volume = stock_data.get('volume', 'N/A')
                if isinstance(volume, (int, float)):
                    volume_str = f"{volume:,.0f}"
                else:
                    volume_str = volume
                st.metric(
                    label="Volume",
                    value=volume_str
                )
            
            st.markdown("---")
            
            # Additional information
            col1, col2, col3 = st.columns(3)
            
            with col1:
                st.subheader("📊 Today's Data")
                open_val = stock_data.get('open', 'N/A')
                if isinstance(open_val, str) and open_val != 'N/A':
                    open_val = float(open_val.replace(',', ''))
                st.write(f"**Open:** {currency}{open_val:.2f}" if isinstance(open_val, (int, float)) else f"**Open:** {open_val}")
                
                prev_close = stock_data.get('previousClose', 'N/A')
                if isinstance(prev_close, str) and prev_close != 'N/A':
                    prev_close = float(prev_close.replace(',', ''))
                st.write(f"**Previous Close:** {currency}{prev_close:.2f}" if isinstance(prev_close, (int, float)) else f"**Previous Close:** {prev_close}")
                
                st.write(f"**Change:** {currency}{stock_data['change']:.2f}")
                st.write(f"**Change %:** {stock_data['pChange']:.2f}%")
            
            with col2:
                st.subheader("📈 52 Week Range")
                week_52_high = stock_data.get('week52High', 'N/A')
                week_52_low = stock_data.get('week52Low', 'N/A')
                
                if isinstance(week_52_high, str) and week_52_high != 'N/A':
                    try:
                        week_52_high = float(week_52_high.replace(',', ''))
                        st.write(f"**High:** {currency}{week_52_high:.2f}")
                    except:
                        st.write(f"**High:** {week_52_high}")
                elif isinstance(week_52_high, (int, float)):
                    st.write(f"**High:** {currency}{week_52_high:.2f}")
                else:
                    st.write(f"**High:** N/A")
                
                if isinstance(week_52_low, str) and week_52_low != 'N/A':
                    try:
                        week_52_low = float(week_52_low.replace(',', ''))
                        st.write(f"**Low:** {currency}{week_52_low:.2f}")
                    except:
                        st.write(f"**Low:** {week_52_low}")
                elif isinstance(week_52_low, (int, float)):
                    st.write(f"**Low:** {currency}{week_52_low:.2f}")
                else:
                    st.write(f"**Low:** N/A")
            
            with col3:
                st.subheader("ℹ️ Info")
                st.write(f"**Symbol:** {stock_data['symbol']}")
                st.write(f"**Source:** {data_source}")
                if 'marketCap' in stock_data:
                    st.write(f"**Market Cap:** {stock_data.get('marketCap', 'N/A')}")
            
            st.markdown("---")
            
            # Price visualization (simple line chart)
            st.subheader("📊 Price Overview")
            
            # Create a simple visualization showing today's range
            fig = go.Figure()
            
            open_price = stock_data.get('open', stock_data['price'])
            if isinstance(open_price, str):
                try:
                    open_price = float(open_price.replace(',', ''))
                except:
                    open_price = stock_data['price']
            
            high_price = stock_data.get('high', stock_data['price'])
            if isinstance(high_price, str):
                try:
                    high_price = float(high_price.replace(',', ''))
                except:
                    high_price = stock_data['price']
            
            low_price = stock_data.get('low', stock_data['price'])
            if isinstance(low_price, str):
                try:
                    low_price = float(low_price.replace(',', ''))
                except:
                    low_price = stock_data['price']
            
            prev_close_val = stock_data.get('previousClose', stock_data['price'])
            if isinstance(prev_close_val, str):
                try:
                    prev_close_val = float(prev_close_val.replace(',', ''))
                except:
                    prev_close_val = stock_data['price']
            
            fig.add_trace(go.Scatter(
                x=['Previous Close', 'Open', 'Low', 'Current', 'High'],
                y=[prev_close_val, open_price, low_price, stock_data['price'], high_price],
                mode='lines+markers',
                name='Price',
                line=dict(color='#1f77b4', width=3),
                marker=dict(size=10)
            ))
            
            fig.update_layout(
                title=f'{stock_symbol} - Today\'s Price Movement',
                yaxis_title=f'Price ({currency})',
                template='plotly_white',
                height=400,
                showlegend=False
            )
            
            st.plotly_chart(fig, use_container_width=True)
            
            # Data summary table
            with st.expander("📋 View All Data"):
                data_df = pd.DataFrame([stock_data]).T
                data_df.columns = ['Value']
                data_df = data_df[data_df.index != 'success']
                data_df = data_df[data_df.index != 'error']
                st.dataframe(data_df, use_container_width=True)
            
            # Last update time
            st.caption(f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            st.caption(f"Data source: {data_source}")
            
            # Auto-refresh logic
            if auto_refresh:
                time.sleep(refresh_interval)
                st.rerun()
                
    except Exception as e:
        st.error(f"❌ Error: {str(e)}")
        st.info("💡 Try switching to a different data source or check your internet connection")

else:
    # Welcome screen
    st.info("👈 Please select a data source and enter a stock symbol in the sidebar!")
    
    st.subheader("📌 How to use:")
    st.write("""
    1. **Select Data Source**: Choose between NSE India, Yahoo Finance, or NIFTY 50
    2. **NSE India**: Enter symbol without .NS (e.g., RELIANCE, TCS, INFY)
    3. **Yahoo Finance**: Can use Indian stocks with .NS or US stocks
    4. **Enable auto-refresh** for live updates
    5. **No API key required** - Uses web scraping
    """)
    
    st.subheader("⚠️ Important Notes:")
    st.warning("""
    - Data is fetched via web scraping from public websites
    - There might be slight delays compared to real-time APIs
    - Some websites may rate-limit requests
    - This is for educational purposes
    - For production use, consider using official APIs
    """)
    
    st.subheader("📊 Features:")
    col1, col2 = st.columns(2)
    
    with col1:
        st.write("✅ Live price updates (no API key)")
        st.write("✅ Multiple data sources")
        st.write("✅ NSE India stocks")
        st.write("✅ NIFTY 50 Index")
    
    with col2:
        st.write("✅ Price change tracking")
        st.write("✅ 52-week high/low")
        st.write("✅ Auto-refresh capability")
        st.write("✅ Simple visualizations")